import difflib
from datetime import datetime
from pathlib import Path

from app.services.doctor_core import BACKUPS_DIR, digest, ensure_dirs, now
from app.services.doctor_reports import load_report, save_report
from app.services.doctor_scan import counts, scan
from app.services.doctor_sites import find_site, run_php

DIFF_LINES = 300


def action(site, code, title, file, status, detail=""):
    return {"site": site, "code": code, "title": title, "file": file, "status": status, "detail": detail}


def parse_selection(selected, sites):
    wanted: dict[str, tuple[dict, set[str]]] = {}
    for value in selected:
        name, _, code = value.partition("|")
        site = find_site(sites, name)
        if site is not None and code:
            wanted.setdefault(name, (site, set()))[1].add(code)
    return wanted


def build_plan(site, codes, sites):
    root = Path(site["path"])
    before = scan(site, sites)
    picked = [i for i in before["items"] if i["code"] in codes and i["edits"]]
    skipped = sorted(codes - {i["code"] for i in picked})
    per_file: dict[str, list] = {}
    for entry in picked:
        for rel, transform in entry["edits"]:
            per_file.setdefault(rel, []).append((entry, transform))
    files = []
    for rel, steps in per_file.items():
        row = {"rel": rel, "steps": steps, "data": b"", "text": "", "updated": "", "touched": [], "error": ""}
        try:
            data = (root / rel).read_bytes()
            text = data.decode("utf-8")
        except (OSError, UnicodeDecodeError) as error:
            row["error"] = str(error)
            files.append(row)
            continue
        updated = text
        touched = []
        for entry, transform in steps:
            result = transform(updated)
            if result != updated:
                touched.append(entry)
                updated = result
        row.update(data=data, text=text, updated=updated, touched=touched)
        files.append(row)
    return {"site": site, "root": root, "before": before, "skipped": skipped, "files": files}


def diff_lines(rel, before, after):
    context = 0 if rel == ".env" else 2
    rows = []
    added = 0
    removed = 0
    for line in difflib.unified_diff(
        before.splitlines(), after.splitlines(), fromfile=rel, tofile=rel, lineterm="", n=context
    ):
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("@@"):
            kind = "hunk"
        elif line.startswith("+"):
            kind = "add"
            added += 1
        elif line.startswith("-"):
            kind = "del"
            removed += 1
        else:
            kind = "ctx"
        rows.append({"kind": kind, "text": line})
    return rows[:DIFF_LINES], added, removed, len(rows) > DIFF_LINES


def preview(selected, sites):
    results = []
    for name, (site, codes) in parse_selection(selected, sites).items():
        plan = build_plan(site, codes, sites)
        files = []
        for row in plan["files"]:
            if row["error"]:
                files.append({
                    "file": row["rel"], "status": "failed", "detail": row["error"], "codes": [],
                    "diff": [], "added": 0, "removed": 0, "truncated": False,
                })
                continue
            if not row["touched"]:
                continue
            rows, added, removed, truncated = diff_lines(row["rel"], row["text"], row["updated"])
            files.append({
                "file": row["rel"], "status": "change", "detail": "",
                "codes": [e["code"] for e in row["touched"]],
                "diff": rows, "added": added, "removed": removed, "truncated": truncated,
            })
        results.append({
            "site": name,
            "version": plan["before"]["version"],
            "files": files,
            "skipped": plan["skipped"],
        })
    return results


def clear_caches(php, root, name, actions):
    for command in ("config:clear", "view:clear"):
        ok, _ = run_php(php, root, "artisan", command)
        actions.append(action(name, "CACHE", f"php artisan {command}", "", "applied" if ok else "failed"))


def apply(selected, sites):
    wanted = parse_selection(selected, sites)
    if not wanted:
        return None
    ensure_dirs()
    rid = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = BACKUPS_DIR / rid
    actions = []
    manifest = []
    summaries = []
    for name, (site, codes) in wanted.items():
        php = site.get("php", "php")
        plan = build_plan(site, codes, sites)
        root = plan["root"]
        before = plan["before"]
        for code in plan["skipped"]:
            actions.append(action(name, code, code, "", "skipped", "No automatic fix available or the issue is already gone"))
        site_changed = False
        for row in plan["files"]:
            rel = row["rel"]
            path = root / rel
            if row["error"]:
                for entry, _ in row["steps"]:
                    actions.append(action(name, entry["code"], entry["title"], rel, "failed", row["error"]))
                continue
            touched = row["touched"]
            if not touched:
                continue
            data = row["data"]
            backup = backup_root / name / rel
            try:
                backup.parent.mkdir(parents=True, exist_ok=True)
                backup.write_bytes(data)
            except OSError as error:
                for entry in touched:
                    actions.append(action(name, entry["code"], entry["title"], rel, "failed", f"Backup failed, file not changed: {error}"))
                continue
            new_data = row["updated"].encode("utf-8")
            try:
                path.write_bytes(new_data)
            except OSError as error:
                for entry in touched:
                    actions.append(action(name, entry["code"], entry["title"], rel, "failed", str(error)))
                continue
            if rel.endswith(".php") and not rel.endswith(".blade.php"):
                ok, _ = run_php(php, root, "-l", str(path))
                if not ok:
                    path.write_bytes(data)
                    for entry in touched:
                        actions.append(action(name, entry["code"], entry["title"], rel, "failed", "PHP check failed, original restored"))
                    continue
            manifest.append({
                "site": name,
                "root": str(root),
                "php": php,
                "file": rel,
                "before": digest(data),
                "after": digest(new_data),
                "codes": [e["code"] for e in touched],
            })
            site_changed = True
            for entry in touched:
                actions.append(action(name, entry["code"], entry["title"], rel, "applied"))
        if site_changed:
            clear_caches(php, root, name, actions)
        after = scan(site, sites)
        summaries.append({
            "site": name,
            "version": before["version"],
            "before": counts(before),
            "after": counts(after),
        })
    save_report({
        "id": rid,
        "created": now(),
        "sites": summaries,
        "actions": actions,
        "manifest": manifest,
        "rolled_back": False,
        "rollback": [],
    })
    return rid


def rollback(rid):
    report = load_report(rid)
    if report is None:
        return None
    results = []
    touched = {}
    for entry in report["manifest"]:
        path = Path(entry["root"]) / entry["file"]
        backup = BACKUPS_DIR / rid / entry["site"] / entry["file"]
        row = {"site": entry["site"], "file": entry["file"]}
        if not backup.is_file():
            results.append({**row, "status": "failed", "detail": "Backup file not found"})
            continue
        try:
            current = path.read_bytes() if path.is_file() else None
            if current is not None and digest(current) == entry["before"]:
                results.append({**row, "status": "restored", "detail": "Already original"})
                continue
            if current is not None and digest(current) != entry["after"]:
                results.append({**row, "status": "skipped", "detail": "File changed after the fix, left untouched"})
                continue
            path.write_bytes(backup.read_bytes())
        except OSError as error:
            results.append({**row, "status": "failed", "detail": str(error)})
            continue
        results.append({**row, "status": "restored", "detail": ""})
        touched[entry["site"]] = entry
    for entry in touched.values():
        for command in ("config:clear", "view:clear"):
            run_php(entry["php"], Path(entry["root"]), "artisan", command)
    report["rollback"] = results
    report["rolled_back"] = bool(results) and all(r["status"] == "restored" for r in results)
    report["rolled_back_at"] = now()
    save_report(report)
    return report