import re
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

from app.services import doctor_ai
from app.services.doctor_core import LOCAL_HOST, Edit, finding, slug
from app.services.doctor_edits import (
    add_bootstrap_pagination,
    add_csrf,
    env_session_config,
    set_env,
)
from app.services.doctor_sites import cookie_name, tail

LOG_DAYS = 7
LOG_FILES = 2
LOG_GROUPS = 5
LOG_ERROR = re.compile(r"^\[([\d\- :]+)\]\s+\w+\.ERROR:\s*(.+)$", re.M)
ABSOLUTE_LINK = re.compile(r"""(?:href|src|action)=["']/(?!/)""")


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


def check_log(root: Path):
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