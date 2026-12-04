import difflib
import hashlib
import json
import os
import re
import subprocess
from collections.abc import Callable, Iterator
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from dotenv import dotenv_values

from app.services import doctor_ai

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
DATA_DIR = Path.home() / "qahives_doctor"
REPORTS_DIR = DATA_DIR / "reports"
BACKUPS_DIR = DATA_DIR / "backups"
SCAN_DEPTH = 2
SKIP_DIRS = {"vendor", "node_modules", "storage", "public", "cgi-bin", "tmp", "cache", "logs"}
LOG_DAYS = 7
LOG_FILES = 2
LOG_GROUPS = 5
DIFF_LINES = 300

Transform = Callable[[str], str]
Edit = tuple[str, Transform]

LEVELS = {"error": 0, "warn": 1, "info": 2, "ok": 3}
REPORT_ID = re.compile(r"^\d{8}-\d{6}$")
LOG_ERROR = re.compile(r"^\[([\d\- :]+)\]\s+\w+\.ERROR:\s*(.+)$", re.M)
OPEN_FORM = re.compile(r"<form\b(?:\{\{.*?\}\}|\{!!.*?!!\}|\{(?![{!])|[^>{])*?>", re.S | re.I)
CLOSE_FORM = re.compile(r"</form>", re.I)
PROTECTED_BLOCKS = re.compile(
    r"<script\b.*?</script>|<template\b.*?</template>|@verbatim.*?@endverbatim|\{\{--.*?--\}\}|<!--.*?-->",
    re.S | re.I,
)
POST_METHOD = re.compile(r"""method\s*=\s*["']post["']""", re.I)
ACTION_ATTR = re.compile(r"""action\s*=\s*["']([^"']+)["']""", re.I)
CSRF_TOKEN = re.compile(r"""@csrf|csrf_field\s*\(|csrf_token\s*\(|name\s*=\s*["']_token["']""", re.I)
ABSOLUTE_LINK = re.compile(r"""(?:href|src|action)=["']/(?!/)""")
SESSION_COOKIE_LITERAL = re.compile(r"""(['"]cookie['"]\s*=>\s*)(['"][^'"]*['"])(\s*,)""")
SESSION_PATH_LITERAL = re.compile(r"""(['"]path['"]\s*=>\s*)(['"][^'"]*['"])(\s*,)""")
LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\.test$|\.local$)", re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def finding(level, code, title, detail="", fix="", edits: list[Edit] | None = None, key=""):
    items = edits or []
    return {
        "id": digest(f"{code}|{title}|{key or detail}".encode())[:10],
        "level": level,
        "code": code,
        "title": title,
        "detail": detail,
        "fix": fix,
        "edits": items,
        "safe": bool(items) and all(rel == ".env" for rel, _ in items),
    }


def ensure_dirs():
    DATA_DIR.mkdir(mode=0o700, exist_ok=True)
    REPORTS_DIR.mkdir(exist_ok=True)
    BACKUPS_DIR.mkdir(exist_ok=True)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def slug(value):
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def is_laravel(path: Path) -> bool:
    return (path / "artisan").is_file() and (path / "bootstrap" / "app.php").is_file()


def scan_roots() -> list[Path]:
    raw = dotenv_values(ENV_FILE).get("DOCTOR_SCAN_ROOTS") or ""
    roots = [Path(p.strip()).expanduser() for p in raw.split(",") if p.strip()]
    return roots or [ROOT.parent]


def walk(directory: Path, depth: int) -> Iterator[Path]:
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


def unique_name(base: Path, path: Path, taken: set[str]) -> str:
    try:
        parts = list(path.relative_to(base).parts)
    except ValueError:
        parts = [path.name]
    if len(parts) > 1 and parts[-1] == "public_html":
        parts = parts[:-1]
    name = re.sub(r"[^A-Za-z0-9_-]+", "_", "-".join(parts)).strip("_") or "site"
    candidate = name
    counter = 2
    while candidate in taken:
        candidate = f"{name}_{counter}"
        counter += 1
    taken.add(candidate)
    return candidate


def load_sites():
    php = dotenv_values(ENV_FILE).get("DOCTOR_PHP") or "php"
    sites = []
    taken: set[str] = set()
    seen: set[Path] = set()
    for base in scan_roots():
        if not base.is_dir():
            continue
        for path in walk(base, SCAN_DEPTH):
            resolved = path.resolve()
            if resolved in seen:
                continue
            seen.add(resolved)
            env = read_env(resolved)
            sites.append({
                "name": unique_name(base, path, taken),
                "path": str(resolved),
                "url": env.get("APP_URL", "").rstrip("/"),
                "php": php,
            })
    return sorted(sites, key=lambda s: s["name"].lower())


def find_site(sites, name):
    return next((s for s in sites if s["name"] == name), None)


def read_env(root):
    data = {}
    path = root / ".env"
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return data
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        data[key.strip()] = value.strip().strip('"').strip("'")
    return data


def set_env(text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.M)
    line = f"{key}={value}"
    if pattern.search(text):
        return pattern.sub(lambda _: line, text, count=1)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + line + "\n"


def env_session_config(text: str) -> str:
    text = SESSION_COOKIE_LITERAL.sub(
        lambda m: f"{m.group(1)}env('SESSION_COOKIE', {m.group(2)}){m.group(3)}", text
    )
    return SESSION_PATH_LITERAL.sub(
        lambda m: f"{m.group(1)}env('SESSION_PATH', {m.group(2)}){m.group(3)}", text
    )


def add_csrf(text: str, host: str) -> str:
    blocked = [(m.start(), m.end()) for m in PROTECTED_BLOCKS.finditer(text)]
    points = []
    for match in OPEN_FORM.finditer(text):
        if any(start <= match.start() < end for start, end in blocked):
            continue
        opening = match.group(0)
        if not POST_METHOD.search(opening):
            continue
        close = CLOSE_FORM.search(text, match.end())
        body = text[match.end(): close.start() if close else len(text)]
        if CSRF_TOKEN.search(body):
            continue
        action = ACTION_ATTR.search(opening)
        if action and urlparse(action.group(1)).netloc not in ("", host):
            continue
        points.append(match.end())
    for index in reversed(points):
        text = text[:index] + "\n@csrf" + text[index:]
    return text


def add_bootstrap_pagination(text: str) -> str:
    if "useBootstrap" in text:
        return text
    boot = re.search(r"public function boot\s*\(\s*\)(?:\s*:\s*void)?\s*\{", text)
    if not boot:
        return text
    text = text[: boot.end()] + "\n        Paginator::useBootstrapFive();" + text[boot.end():]
    if "Illuminate\\Pagination\\Paginator" not in text:
        first = re.search(r"^use\s", text, re.M)
        if first:
            text = text[: first.start()] + "use Illuminate\\Pagination\\Paginator;\n" + text[first.start():]
        else:
            ns = re.search(r"^namespace\s+[^;]+;", text, re.M)
            if ns:
                text = text[: ns.end()] + "\n\nuse Illuminate\\Pagination\\Paginator;" + text[ns.end():]
    return text


def cookie_name(root, env):
    config = root / "config" / "session.php"
    if config.is_file():
        text = config.read_text(encoding="utf-8", errors="ignore")
        match = re.search(r"""['"]cookie['"]\s*=>\s*['"]([^'"]+)['"]""", text)
        if match:
            return match.group(1)
    if env.get("SESSION_COOKIE"):
        return env["SESSION_COOKIE"]
    return slug(env.get("APP_NAME", "laravel")) + "_session"


def tail(path, size=200000):
    with path.open("rb") as handle:
        handle.seek(0, 2)
        end = handle.tell()
        handle.seek(max(0, end - size))
        return handle.read().decode("utf-8", errors="ignore")


def owner_command(root, command):
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        try:
            owner = Path(root).owner()
        except (KeyError, OSError):
            owner = ""
        if owner and owner != "root":
            return ["runuser", "-u", owner, "--", *command]
    return list(command)


def run_php(php, root, *args):
    try:
        done = subprocess.run(
            owner_command(root, [php, *args]), cwd=root, capture_output=True, text=True, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired):
        return False, ""
    return done.returncode == 0, (done.stdout or done.stderr).strip()


def laravel_version(php, root):
    ok, output = run_php(php, root, "artisan", "--version")
    return output.splitlines()[0] if ok and output else "unknown"


def check_env(site, root, env, others):
    if not env:
        return [finding("error", "ENV", "No readable .env file", "", "Create .env in the Laravel root.")]
    found = []
    if not env.get("APP_KEY"):
        found.append(finding(
            "error", "APP_KEY", "APP_KEY is empty",
            "Sessions and encrypted data fail.", "Run php artisan key:generate",
        ))
    if env.get("APP_DEBUG", "").lower() == "true":
        found.append(finding(
            "warn", "DEBUG", "APP_DEBUG is true",
            "Error pages expose internals.", "Set APP_DEBUG=false",
            [(".env", lambda t: set_env(t, "APP_DEBUG", "false"))],
        ))
    app_url = env.get("APP_URL", "").strip()
    if not app_url:
        found.append(finding(
            "warn", "APP_URL", "APP_URL is empty",
            "Email links, redirects and asset URLs depend on it.",
            "Set APP_URL to the public URL of this site",
        ))
    elif LOCAL_HOST.search(urlparse(app_url).netloc):
        found.append(finding(
            "warn", "APP_URL", "APP_URL points to a local address",
            f"Found {app_url}. Wrong values break email links and redirects on the live site.",
            "Set APP_URL to the public URL of this site",
        ))
    mine = cookie_name(root, env)
    host = urlparse(site["url"]).netloc.lower()
    clashes = sorted(name for name, cookie in others.items() if cookie == mine)
    if clashes:
        new_cookie = f"{slug(site['name'])}_session"
        path = urlparse(site["url"]).path.rstrip("/") or "/"
        edits: list[Edit] = [
            (".env", lambda t: set_env(set_env(t, "SESSION_COOKIE", new_cookie), "SESSION_PATH", path))
        ]
        if (root / "config" / "session.php").is_file():
            edits.append(("config/session.php", env_session_config))
        found.append(finding(
            "error", "SESSION_COOKIE", "Session cookie name is shared with other sites on the same domain",
            f"{mine} is also used on {host} by: {', '.join(clashes)}. Shared cookies overwrite each other's sessions: 419, logout after payment, wrong user data.",
            f"Set SESSION_COOKIE={new_cookie} and SESSION_PATH={path}",
            edits,
        ))
    if not env.get("MAIL_MAILER"):
        driver = env.get("MAIL_DRIVER")
        if driver:
            found.append(finding(
                "error", "MAIL_MAILER", "MAIL_MAILER is missing",
                "Laravel 12 ignores the old MAIL_DRIVER and only logs mails instead of sending them.",
                f"Set MAIL_MAILER={driver}",
                [(".env", lambda t: set_env(t, "MAIL_MAILER", driver))],
            ))
        else:
            found.append(finding(
                "error", "MAIL_MAILER", "MAIL_MAILER is missing",
                "Laravel 12 defaults to the log mailer, so no mail is sent.",
                "Set MAIL_MAILER=smtp",
            ))
    encryption = env.get("MAIL_ENCRYPTION", "").lower()
    if (encryption == "ssl" or env.get("MAIL_PORT") == "465") and not env.get("MAIL_SCHEME"):
        found.append(finding(
            "info", "MAIL_SCHEME", "MAIL_SCHEME is not set for port 465",
            "Laravel 12 no longer reads MAIL_ENCRYPTION. Setting the scheme makes the TLS mode explicit.",
            "Set MAIL_SCHEME=smtps",
            [(".env", lambda t: set_env(t, "MAIL_SCHEME", "smtps"))],
        ))
    for key in ("MAIL_HOST", "MAIL_PORT", "MAIL_FROM_ADDRESS"):
        if not env.get(key):
            found.append(finding("warn", key, f"{key} is empty", "", f"Set {key} in .env"))
    return found


def check_code(site, root):
    found = []
    host = urlparse(site["url"]).netloc
    views = root / "resources" / "views"
    files = sorted(views.rglob("*.blade.php")) if views.is_dir() else []
    csrf_files = []
    links = 0
    paginated = False
    bootstrap = False
    icon_link = False
    for path in files:
        text = path.read_text(encoding="utf-8", errors="ignore")
        if add_csrf(text, host) != text:
            csrf_files.append(path.relative_to(root).as_posix())
        links += len(ABSOLUTE_LINK.findall(text))
        lowered = text.lower()
        paginated = paginated or "->links(" in text
        bootstrap = bootstrap or "bootstrap" in lowered
        icon_link = icon_link or 'rel="icon"' in lowered or 'rel="shortcut icon"' in lowered
    if csrf_files:
        csrf_edits: list[Edit] = [(rel, lambda t: add_csrf(t, host)) for rel in csrf_files]
        found.append(finding(
            "error", "CSRF", f"{len(csrf_files)} view(s) have POST forms without a CSRF token",
            ", ".join(csrf_files[:10]) + (" ..." if len(csrf_files) > 10 else ""),
            "Add @csrf inside each POST form. This is the usual cause of 419 Page Expired.",
            csrf_edits,
        ))
    if urlparse(site["url"]).path.strip("/") and links:
        found.append(finding(
            "warn", "LINKS", f"{links} absolute links in views skip the sub-path",
            "Links like href=\"/contact\" go to the domain root, not the site folder.",
            "Use url() or asset() helpers",
        ))
    provider = root / "app" / "Providers" / "AppServiceProvider.php"
    custom_pagination = (views / "vendor" / "pagination").is_dir()
    if paginated and bootstrap and not custom_pagination and provider.is_file():
        provider_text = provider.read_text(encoding="utf-8", errors="ignore")
        if add_bootstrap_pagination(provider_text) != provider_text:
            found.append(finding(
                "warn", "PAGINATION", "Pagination uses the Tailwind default view",
                "Laravel 8+ changed the default; Bootstrap sites show broken pagination.",
                "Add Paginator::useBootstrapFive() in AppServiceProvider::boot()",
                [("app/Providers/AppServiceProvider.php", add_bootstrap_pagination)],
            ))
    if not (root / "public" / "favicon.ico").is_file() and not icon_link:
        found.append(finding(
            "warn", "FAVICON", "No favicon found", "", "Copy the favicon into public/ or add a rel=\"icon\" link",
        ))
    if (views / "vendor" / "mail").is_dir():
        found.append(finding(
            "info", "MAIL_VIEWS", "Published mail views from the old version exist",
            "These override the Laravel 12 mail layout and are a common cause of broken email templates.",
            "Compare with php artisan vendor:publish --tag=laravel-mail",
        ))
    return found


def check_log(root):
    logs_dir = root / "storage" / "logs"
    logs = sorted(logs_dir.glob("*.log"), key=lambda p: p.stat().st_mtime)[-LOG_FILES:] if logs_dir.is_dir() else []
    if not logs:
        return [finding("info", "LOG", "No log file yet")]
    cutoff = datetime.now() - timedelta(days=LOG_DAYS)
    groups: dict[str, dict] = {}
    for path in logs:
        for stamp, message in LOG_ERROR.findall(tail(path)):
            try:
                when = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S")
            except ValueError:
                continue
            if when < cutoff:
                continue
            key = message[:200]
            entry = groups.setdefault(key, {"key": key, "message": message[:300], "count": 0, "last": when})
            entry["count"] += 1
            if when > entry["last"]:
                entry["last"] = when
    if not groups:
        return [finding("ok", "LOG", f"No errors in the log in the last {LOG_DAYS} days")]
    ordered = sorted(groups.values(), key=lambda g: g["last"], reverse=True)[:LOG_GROUPS]
    return [
        finding(
            "error",
            "LOG",
            "Recent error in the log",
            f"{g['message']} ({g['count']}x, last {g['last'].strftime('%Y-%m-%d %H:%M')})",
            doctor_ai.hint_for(g["message"]),
            key=g["key"],
        )
        for g in ordered
    ]


def scan(site, sites):
    root = Path(site["path"])
    if not (root / "artisan").is_file():
        return {
            "site": site,
            "version": "unknown",
            "items": [finding("error", "PATH", "Laravel root not found", f"{root} must exist and contain artisan.", "Check that the project folder still exists")],
        }
    host = urlparse(site["url"]).netloc.lower()
    others = {}
    for other in sites:
        if other["name"] == site["name"] or not host:
            continue
        if urlparse(other["url"]).netloc.lower() != host:
            continue
        other_root = Path(other["path"])
        other_env = read_env(other_root)
        if other_env:
            others[other["name"]] = cookie_name(other_root, other_env)
    items = check_env(site, root, read_env(root), others) + check_code(site, root) + check_log(root)
    items.sort(key=lambda x: LEVELS[x["level"]])
    return {"site": site, "version": laravel_version(site.get("php", "php"), root), "items": items}


def counts(result):
    return {
        "error": sum(1 for i in result["items"] if i["level"] == "error"),
        "warn": sum(1 for i in result["items"] if i["level"] == "warn"),
    }


def action(site, code, title, file, status, detail=""):
    return {"site": site, "code": code, "title": title, "file": file, "status": status, "detail": detail}


def ai_provider():
    return doctor_ai.active_provider(ENV_FILE)


def explain(name, sites):
    site = find_site(sites, name)
    if site is None:
        return None
    result = scan(site, sites)
    pending = [i for i in result["items"] if not i["edits"] and i["level"] in ("error", "warn")]
    return doctor_ai.explain(ENV_FILE, pending, result["version"])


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
    if not REPORTS_DIR.is_dir():
        return []
    rows = []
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