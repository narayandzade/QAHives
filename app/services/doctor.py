import difflib
import fnmatch
import hashlib
import json
import os
import re
import subprocess
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import TypeAlias
from urllib.parse import urlparse

from dotenv import dotenv_values

from app.services import pointers as P

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
DATA_DIR = Path.home() / "qahives_doctor"
REPORTS_DIR = DATA_DIR / "reports"
BACKUPS_DIR = DATA_DIR / "backups"
SKIP_DIRS = {"vendor", "node_modules", "storage", "public", "cgi-bin", "tmp", "cache", "logs"}
SOURCE_FOLDERS = ("app", "routes", "config", "bootstrap", "resources/views")
LEVELS = {"error": 0, "warn": 1, "info": 2, "ok": 3}
REPORT_ID = re.compile(r"^\d{8}-\d{6}$")
LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\.test$|\.local$)", re.I)
LOG_ERROR = re.compile(r"^\[([\d\- :]+)\]\s+\w+\.ERROR:\s*(.+)$", re.M)
DIFF_LINES = 300

Transform: TypeAlias = Callable[[str], str]
EditList: TypeAlias = list[tuple[str, Transform]]

OPEN_FORM = re.compile(r"<form\b(?:\{\{.*?\}\}|\{!!.*?!!\}|\{(?![{!])|[^>{])*?>", re.S | re.I)
CLOSE_FORM = re.compile(r"</form>", re.I)
PROTECTED = re.compile(
    r"<script\b.*?</script>|<template\b.*?</template>|@verbatim.*?@endverbatim|\{\{--.*?--\}\}|<!--.*?-->",
    re.S | re.I,
)
POST_METHOD = re.compile(r"""method\s*=\s*["']post["']""", re.I)
ACTION_ATTR = re.compile(r"""action\s*=\s*["']([^"']+)["']""", re.I)
CSRF_TOKEN = re.compile(r"""@csrf|csrf_field\s*\(|csrf_token\s*\(|name\s*=\s*["']_token["']""", re.I)
COOKIE_LITERAL = re.compile(r"""(['"]cookie['"]\s*=>\s*)(['"][^'"]*['"])(\s*,)""")
PATH_LITERAL = re.compile(r"""(['"]path['"]\s*=>\s*)(['"][^'"]*['"])(\s*,)""")


def digest(data):
    return hashlib.sha256(data).hexdigest()


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def slug(value):
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def ensure_dirs():
    DATA_DIR.mkdir(mode=0o700, exist_ok=True)
    REPORTS_DIR.mkdir(exist_ok=True)
    BACKUPS_DIR.mkdir(exist_ok=True)


def is_laravel(path):
    return (path / "artisan").is_file() and (path / "bootstrap" / "app.php").is_file()


def walk(directory, depth):
    try:
        children = sorted(
            p for p in directory.iterdir()
            if p.is_dir() and not p.name.startswith(".") and p.name not in SKIP_DIRS
        )
    except OSError:
        return
    for child in children:
        if child.resolve() == ROOT:
            continue
        if is_laravel(child):
            yield child
        elif depth > 1:
            yield from walk(child, depth - 1)


def unique_name(base, path, taken):
    try:
        parts = list(path.relative_to(base).parts)
    except ValueError:
        parts = [path.name]
    if len(parts) > 1 and parts[-1] == "public_html":
        parts = parts[:-1]
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", "-".join(parts)).strip("_") or "site"
    candidate, counter = name, 2
    while candidate in taken:
        candidate = f"{name}_{counter}"
        counter += 1
    taken.add(candidate)
    return candidate


def read_env(root):
    data = {}
    try:
        lines = (root / ".env").read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return data
    for line in lines:
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def load_sites():
    values = dotenv_values(ENV_FILE)
    php = values.get("DOCTOR_PHP") or "php"
    raw = values.get("DOCTOR_SCAN_ROOTS") or ""
    roots = [Path(p.strip()).expanduser() for p in raw.split(",") if p.strip()] or [ROOT.parent]
    sites, taken, seen = [], set(), set()
    for base in roots:
        if not base.is_dir():
            continue
        for path in walk(base, 2):
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            sites.append({
                "name": unique_name(base, path, taken),
                "path": str(resolved),
                "url": read_env(resolved).get("APP_URL", "").rstrip("/"),
                "php": php,
            })
    return sorted(sites, key=lambda s: s["name"].lower())


def find_site(sites, name):
    return next((s for s in sites if s["name"] == name), None)


def run_php(php, root, *args):
    command = [php, *args]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        try:
            owner = Path(root).owner()
        except (KeyError, OSError):
            owner = ""
        if owner and owner != "root":
            command = ["runuser", "-u", owner, "--", *command]
    try:
        done = subprocess.run(command, cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    return done.returncode == 0, (done.stdout or done.stderr).strip()


def laravel_version(php, root):
    ok, output = run_php(php, root, "artisan", "--version")
    return output.splitlines()[0] if ok and output else "unknown"


def set_env(text, key, value):
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.M)
    line = f"{key}={value}"
    if pattern.search(text):
        return pattern.sub(lambda _: line, text, count=1)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + line + "\n"


def env_edit(pairs) -> EditList:
    def run(text: str) -> str:
        for key, value in pairs.items():
            text = set_env(text, key, value)
        return text
    return [(".env", run)]


def session_config(text: str) -> str:
    text = COOKIE_LITERAL.sub(lambda m: f"{m.group(1)}env('SESSION_COOKIE', {m.group(2)}){m.group(3)}", text)
    return PATH_LITERAL.sub(lambda m: f"{m.group(1)}env('SESSION_PATH', {m.group(2)}){m.group(3)}", text)


def add_csrf(text: str, host: str) -> str:
    blocked = [(m.start(), m.end()) for m in PROTECTED.finditer(text)]
    points = []
    for match in OPEN_FORM.finditer(text):
        if any(a <= match.start() < b for a, b in blocked):
            continue
        opening = match.group(0)
        if not POST_METHOD.search(opening):
            continue
        close = CLOSE_FORM.search(text, match.end())
        if CSRF_TOKEN.search(text[match.end(): close.start() if close else len(text)]):
            continue
        action = ACTION_ATTR.search(opening)
        if action and urlparse(action.group(1)).netloc not in ("", host):
            continue
        points.append(match.end())
    for index in reversed(points):
        text = text[:index] + "\n@csrf" + text[index:]
    return text


def cookie_name(root, env):
    config = root / "config" / "session.php"
    if config.is_file():
        match = re.search(
            r"""['"]cookie['"]\s*=>\s*['"]([^'"]+)['"]""", config.read_text(encoding="utf-8", errors="ignore")
        )
        if match:
            return match.group(1)
    return env.get("SESSION_COOKIE") or slug(env.get("APP_NAME", "laravel")) + "_session"


def source_files(root):
    rows = []
    for folder in SOURCE_FOLDERS:
        base = root / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.php")):
            rel = path.relative_to(root).as_posix()
            if rel.startswith("bootstrap/cache"):
                continue
            try:
                if path.stat().st_size <= 400000:
                    rows.append((rel, path.read_text(encoding="utf-8", errors="ignore")))
            except OSError:
                continue
    return rows


def tail(path, size=200000):
    with path.open("rb") as handle:
        handle.seek(0, 2)
        handle.seek(max(0, handle.tell() - size))
        return handle.read().decode("utf-8", errors="ignore")


def make(p, ctx, detail="", file="", edits=None, key="", title="", fix="", name=""):
    items = edits or []
    title = (title or p["title"]).replace("{gw}", name.title())
    level = p["live_level"] if ctx["live"] and p.get("live_level") else p["level"]
    detail = detail or p.get("detail", "")
    return {
        "id": digest(f"{p['code']}|{title}|{key or detail}".encode())[:10],
        "level": level,
        "code": p["code"],
        "title": title,
        "detail": detail,
        "fix": fix or p["fix"],
        "edits": items,
        "safe": bool(items) and all(rel == ".env" for rel, _ in items),
        "area": p["area"],
        "file": file or p.get("file", ""),
    }


def more(rows):
    return ", ".join(rows[:8]) + (" ..." if len(rows) > 8 else "")


def k_no_env(p, ctx):
    return [] if ctx["env"] else [make(p, ctx)]


def k_env_empty(p, ctx):
    missing = [k for k in p["keys"] if not ctx["env"].get(k)]
    return [make(p, ctx, detail=", ".join(missing))] if missing else []


def k_env_bad(p, ctx):
    value = ctx["env"].get(p["key"], "")
    if not re.search(p["bad"], value, re.I):
        return []
    edits = env_edit(p["set"]) if p.get("set") else None
    return [make(p, ctx, detail=f"{p['key']}={value or '(empty)'}", edits=edits)]


def k_code_has(p, ctx):
    rows = [
        rel for rel, text in ctx["code"]
        if re.search(p["files"], rel) and re.search(p["regex"], text)
        and (not p.get("also") or re.search(p["also"], text))
    ]
    return [make(p, ctx, detail=more(rows), file=rows[0], key=",".join(rows))] if rows else []


def k_file_lacks(p, ctx):
    rows = [
        rel for rel, text in ctx["code"]
        if re.search(p["files"], rel) and re.search(p["has"], text) and not re.search(p["lacks"], text)
        and not (p.get("skip") and re.search(p["skip"], text))
    ]
    return [make(p, ctx, detail=more(rows), file=rows[0], key=",".join(rows))] if rows else []


def k_code_lacks(p, ctx):
    gate_file, gate_text = p["gate"]
    need_file, need_text = p["needs"]
    gate = next((rel for rel, text in ctx["code"] if re.search(gate_file, rel) and re.search(gate_text, text)), None)
    if not gate or any(re.search(need_file, rel) and re.search(need_text, text) for rel, text in ctx["code"]):
        return []
    return [make(p, ctx, file=gate)]


def k_mail_view(p, ctx):
    views = {rel for rel, _ in ctx["code"] if rel.startswith("resources/views/")}
    missing = []
    for rel, text in ctx["code"]:
        if not re.search(p["files"], rel):
            continue
        for match in re.finditer(p["regex"], text):
            name = match.group(1) or match.group(2)
            target = "resources/views/" + name.replace(".", "/")
            if target + ".blade.php" not in views and target + ".php" not in views:
                missing.append((rel, name))
    if not missing:
        return []
    return [make(
        p, ctx,
        title=p["title"].replace("{n}", str(len(missing))),
        detail="; ".join(f"{r} needs {n}" for r, n in missing[:6]),
        file=missing[0][0],
        key=",".join(f"{r}:{n}" for r, n in missing),
    )]


def k_csrf(p, ctx):
    host = urlparse(ctx["site"]["url"]).netloc
    files = [
        rel for rel, text in ctx["code"]
        if rel.startswith("resources/views/") and rel.endswith(".blade.php") and add_csrf(text, host) != text
    ]
    if not files:
        return []
    edits: EditList = [(rel, lambda t: add_csrf(t, host)) for rel in files]
    return [make(
        p, ctx,
        title=p["title"].replace("{n}", str(len(files))),
        detail=more(files), file=files[0],
        edits=edits,
    )]


def k_cookie(p, ctx):
    site, root = ctx["site"], ctx["root"]
    mine = cookie_name(root, ctx["env"])
    clashes = sorted(n for n, c in ctx["others"].items() if c == mine)
    if not clashes:
        return []
    new = f"{slug(site['name'])}_session"
    path = urlparse(site["url"]).path.rstrip("/") or "/"
    edits: EditList = [(".env", lambda t: set_env(set_env(t, "SESSION_COOKIE", new), "SESSION_PATH", path))]
    if (root / "config" / "session.php").is_file():
        edits.append(("config/session.php", session_config))
    return [make(
        p, ctx, detail=f"{mine} is also used by: {', '.join(clashes)}",
        fix=f"Set SESSION_COOKIE={new} and SESSION_PATH={path}", edits=edits, file=".env",
    )]


def k_gateway_empty(p, ctx):
    rows = []
    for name, keys in sorted(ctx["gateways"].items()):
        empty = [k for k in keys if re.search(p["secret"], k, re.I) and not ctx["env"].get(k)]
        if empty:
            rows.append(make(p, ctx, detail=", ".join(empty), key=name, name=name))
    return rows


def k_gateway_test(p, ctx):
    rows = []
    for name, keys in sorted(ctx["gateways"].items()):
        for key in keys:
            value = ctx["env"].get(key, "").strip().lower()
            if value and (re.search(p["test_value"], value) or (re.search(p["mode_key"], key) and value in p["mode_test"])):
                rows.append(make(p, ctx, key=name, name=name))
                break
    return rows


def k_csrf_hooks(p, ctx):
    patterns = []
    for rel, text in ctx["code"]:
        if rel == "bootstrap/app.php" or rel.endswith("Middleware/VerifyCsrfToken.php"):
            starts = [i for i in (text.find("validateCsrfTokens"), text.find("$except")) if i >= 0]
            if starts:
                start = min(starts)
                patterns += [m.group(1).strip("/") for m in re.finditer(r"""['"]([^'"\s]+)['"]""", text[start:start + 2000])]
    rows = []
    for rel, text in ctx["code"]:
        if rel != "routes/web.php" or "withoutMiddleware" in text or "VerifyCsrfToken" in text:
            continue
        for match in re.finditer(p["route"], text):
            uri = match.group(1).strip("/")
            if re.search(p["hook"], uri) and not any(fnmatch.fnmatch(uri, x) for x in patterns):
                rows.append("/" + uri)
    return [make(p, ctx, detail=more(rows), file="routes/web.php", key=",".join(rows))] if rows else []


def k_log(p, ctx):
    folder = ctx["root"] / "storage" / "logs"
    logs = sorted(folder.glob("*.log"), key=lambda f: f.stat().st_mtime)[-p["files"]:] if folder.is_dir() else []
    cutoff = datetime.now() - timedelta(days=p["days"])
    groups = {}
    for log in logs:
        for stamp, message in LOG_ERROR.findall(tail(log)):
            try:
                when = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            if when < cutoff:
                continue
            group = groups.setdefault(message[:200], {"msg": message[:300], "n": 0, "last": when})
            group["n"] += 1
            group["last"] = max(group["last"], when)
    top = sorted(groups.values(), key=lambda g: g["last"], reverse=True)[:p["groups"]]
    rows = []
    for g in top:
        hint = next((t for r, t in P.LOG_HINTS if re.search(r, g["msg"], re.I)), "Fix the cause shown in this entry")
        rows.append(make(
            p, ctx, detail=f"{g['msg']} ({g['n']}x, last {g['last']:%Y-%m-%d %H:%M})",
            key=g["msg"][:200], fix=hint, file="storage/logs",
        ))
    return rows


KINDS = {
    "no_env": k_no_env, "env_empty": k_env_empty, "env_bad": k_env_bad, "code_has": k_code_has,
    "file_lacks": k_file_lacks, "code_lacks": k_code_lacks, "mail_view": k_mail_view, "csrf": k_csrf,
    "cookie": k_cookie, "gateway_empty": k_gateway_empty, "gateway_test": k_gateway_test,
    "csrf_hooks": k_csrf_hooks, "log": k_log,
}


def applies(p, ctx):
    when = p.get("when")
    if when == "live":
        return ctx["live"]
    if when == "gateway":
        return bool(ctx["gateways"])
    if when == "live+gateway":
        return ctx["live"] and bool(ctx["gateways"])
    if isinstance(when, tuple):
        return re.search(when[1], ctx["env"].get(when[0], ""), re.I) is not None
    return True


def detect_gateways(root, env):
    try:
        composer = (root / "composer.json").read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        composer = ""
    found = {}
    for name, prefixes in P.GATEWAYS.items():
        keys = sorted(k for k in env if k.upper().startswith(prefixes))
        if keys or name in composer:
            found[name] = keys
    return found


def is_live(env):
    if env.get("APP_ENV", "").lower() in ("production", "prod", "live"):
        return True
    host = urlparse(env.get("APP_URL", "").strip()).netloc
    return bool(host) and not LOCAL_HOST.search(host)


def scan(site, sites):
    root = Path(site["path"])
    ctx = {"site": site, "root": root, "env": {}, "code": [], "live": False, "gateways": {}, "others": {}}
    if not (root / "artisan").is_file():
        return {"site": site, "version": "unknown", "items": [make(P.PATH, ctx, detail=f"{root} must exist and contain artisan")]}
    host = urlparse(site["url"]).netloc.lower()
    for other in sites:
        if other["name"] != site["name"] and host and urlparse(other["url"]).netloc.lower() == host:
            other_root = Path(other["path"])
            other_env = read_env(other_root)
            if other_env:
                ctx["others"][other["name"]] = cookie_name(other_root, other_env)
    env = read_env(root)
    ctx.update(env=env, code=source_files(root), live=is_live(env), gateways=detect_gateways(root, env))
    items = []
    for p in P.POINTERS:
        if not env and p["kind"] != "no_env":
            continue
        if applies(p, ctx):
            items += KINDS[p["kind"]](p, ctx)
    items.sort(key=lambda x: LEVELS[x["level"]])
    return {"site": site, "version": laravel_version(site.get("php", "php"), root), "items": items}


def counts(result):
    return {
        "error": sum(1 for i in result["items"] if i["level"] == "error"),
        "warn": sum(1 for i in result["items"] if i["level"] == "warn"),
    }


def parse_selection(selected, sites):
    wanted = {}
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
    per_file = {}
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
        updated, touched = text, []
        for entry, transform in steps:
            result = transform(updated)
            if result != updated:
                touched.append(entry)
                updated = result
        row.update(data=data, text=text, updated=updated, touched=touched)
        files.append(row)
    return {"root": root, "before": before, "skipped": skipped, "files": files}


def diff_lines(rel, before, after):
    rows, added, removed = [], 0, 0
    for line in difflib.unified_diff(
        before.splitlines(), after.splitlines(), fromfile=rel, tofile=rel, lineterm="", n=0 if rel == ".env" else 2
    ):
        if line.startswith(("+++", "---")):
            continue
        if line.startswith("@@"):
            kind = "hunk"
        elif line.startswith("+"):
            kind, added = "add", added + 1
        elif line.startswith("-"):
            kind, removed = "del", removed + 1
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
                files.append({"file": row["rel"], "status": "failed", "detail": row["error"], "codes": [],
                              "diff": [], "added": 0, "removed": 0, "truncated": False})
            elif row["touched"]:
                rows, added, removed, truncated = diff_lines(row["rel"], row["text"], row["updated"])
                files.append({"file": row["rel"], "status": "change", "detail": "",
                              "codes": [e["code"] for e in row["touched"]],
                              "diff": rows, "added": added, "removed": removed, "truncated": truncated})
        results.append({"site": name, "version": plan["before"]["version"], "files": files, "skipped": plan["skipped"]})
    return results


def action(site, code, title, file, status, detail=""):
    return {"site": site, "code": code, "title": title, "file": file, "status": status, "detail": detail}


def clear_caches(php, root, name, actions):
    for command in ("config:clear", "view:clear"):
        ok, _ = run_php(php, root, "artisan", command)
        actions.append(action(name, "CACHE", f"php artisan {command}", "", "applied" if ok else "failed"))


def save_report(report):
    ensure_dirs()
    (REPORTS_DIR / f"{report['id']}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")


def load_report(rid):
    if not REPORT_ID.match(rid):
        return None
    path = REPORTS_DIR / f"{rid}.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except ValueError:
        return None


def list_reports():
    rows = []
    if REPORTS_DIR.is_dir():
        for path in sorted(REPORTS_DIR.glob("*.json"), reverse=True):
            report = load_report(path.stem)
            if not report:
                continue
            real = [a for a in report["actions"] if a["code"] != "CACHE"]
            rows.append({
                "id": report["id"],
                "created": report["created"],
                "sites": ", ".join(s["site"] for s in report["sites"]),
                "applied": sum(1 for a in real if a["status"] == "applied"),
                "failed": sum(1 for a in real if a["status"] == "failed"),
                "rolled_back": report["rolled_back"],
            })
    return rows


def apply(selected, sites):
    wanted = parse_selection(selected, sites)
    if not wanted:
        return None
    ensure_dirs()
    rid = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_root = BACKUPS_DIR / rid
    actions, manifest, summaries = [], [], []
    for name, (site, codes) in wanted.items():
        php = site.get("php", "php")
        plan = build_plan(site, codes, sites)
        root, before = plan["root"], plan["before"]
        for code in plan["skipped"]:
            actions.append(action(name, code, code, "", "skipped", "No automatic fix available or the issue is already gone"))
        changed = False
        for row in plan["files"]:
            rel, path = row["rel"], root / row["rel"]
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
                new_data = row["updated"].encode("utf-8")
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
            manifest.append({"site": name, "root": str(root), "php": php, "file": rel,
                             "before": digest(data), "after": digest(new_data), "codes": [e["code"] for e in touched]})
            changed = True
            for entry in touched:
                actions.append(action(name, entry["code"], entry["title"], rel, "applied"))
        if changed:
            clear_caches(php, root, name, actions)
        summaries.append({"site": name, "version": before["version"], "before": counts(before), "after": counts(scan(site, sites))})
    save_report({"id": rid, "created": now(), "sites": summaries, "actions": actions,
                 "manifest": manifest, "rolled_back": False, "rollback": []})
    return rid


def rollback(rid):
    report = load_report(rid)
    if report is None:
        return None
    results, touched = [], {}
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