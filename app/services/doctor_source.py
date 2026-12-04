import re
from urllib.parse import urlparse

from app.services.doctor_core import LOCAL_HOST, finding

SOURCE_FOLDERS = ("app", "routes", "config", "bootstrap", "resources/views")
SOURCE_LIMIT = 400000
SOURCE_MAX = 4000
ENV_CALL = re.compile(
    r"""\benv\(\s*['"]((?:STRIPE|RAZORPAY|RAZOR|PAYPAL|MOLLIE|CASHFREE|PAYTM|PAYU|PHONEPE|MAIL)_\w+)"""
)


def source_files(root):
    rows = []
    for folder in SOURCE_FOLDERS:
        base = root / folder
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*.php")):
            if len(rows) >= SOURCE_MAX:
                return rows
            rel = path.relative_to(root).as_posix()
            if rel.startswith("bootstrap/cache"):
                continue
            try:
                if path.stat().st_size > SOURCE_LIMIT:
                    continue
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            rows.append((rel, text))
    return rows


def site_is_live(env):
    if env.get("APP_ENV", "").lower() in ("production", "prod", "live"):
        return True
    host = urlparse(env.get("APP_URL", "").strip()).netloc
    return bool(host) and not LOCAL_HOST.search(host)


def env_call_files(code, mail):
    rows = []
    for rel, text in code:
        if rel.startswith("config/"):
            continue
        keys = {m.group(1) for m in ENV_CALL.finditer(text)}
        if any(k.startswith("MAIL_") == mail for k in keys):
            rows.append(rel)
    return rows


def env_call_finding(root, files, code, label, area):
    cached = (root / "bootstrap" / "cache" / "config.php").is_file()
    return finding(
        "error" if cached else "warn",
        code,
        f"{label} settings are read with env() outside config files",
        ", ".join(files[:8]) + (" ..." if len(files) > 8 else ""),
        "Move the value into a config file and read it with config(). After config:cache, env() returns null.",
        area=area,
        file=files[0],
    )