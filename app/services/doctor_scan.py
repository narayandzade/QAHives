import re
from pathlib import Path
from urllib.parse import urlparse

from app.services import doctor_ai
from app.services.doctor_checks import check_code, check_env, check_log
from app.services.doctor_core import ENV_FILE, LEVELS, finding
from app.services.doctor_mail import check_mail
from app.services.doctor_payment import check_payment
from app.services.doctor_sites import cookie_name, find_site, laravel_version, read_env
from app.services.doctor_source import source_files

AI_FOCUS = re.compile(
    r"register|signup|verif|mail|notification|payment|checkout|webhook|gateway|order|stripe|razorpay|paypal|paytm|payu|cashfree|phonepe|mollie|invoice|refund",
    re.I,
)
AI_FIRST = ("routes/web.php", "routes/api.php", "bootstrap/app.php", "app/Models/User.php", "app/User.php")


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
    env = read_env(root)
    code = source_files(root)
    items = (
        check_env(site, root, env, others)
        + check_code(site, root)
        + check_mail(root, env, code)
        + check_payment(site, root, env, code)
        + check_log(root)
    )
    items.sort(key=lambda x: LEVELS[x["level"]])
    return {"site": site, "version": laravel_version(site.get("php", "php"), root), "items": items}


def counts(result):
    return {
        "error": sum(1 for i in result["items"] if i["level"] == "error"),
        "warn": sum(1 for i in result["items"] if i["level"] == "warn"),
    }


def ai_provider():
    return doctor_ai.active_provider(ENV_FILE)


def explain(name, sites):
    site = find_site(sites, name)
    if site is None:
        return None
    result = scan(site, sites)
    pending = [i for i in result["items"] if not i["edits"] and i["level"] in ("error", "warn")]
    return doctor_ai.explain(ENV_FILE, pending, result["version"])


def analysis_files(code):
    first = [row for row in code if row[0] in AI_FIRST]
    rest = [
        row for row in code
        if row[0] not in AI_FIRST
        and row[0].startswith(("app/", "resources/views/"))
        and AI_FOCUS.search(row[0])
    ]
    rest.sort(key=lambda row: (not row[0].startswith("app/"), row[0]))
    return first + rest


def analyze(name, sites):
    site = find_site(sites, name)
    if site is None:
        return None
    root = Path(site["path"])
    if not (root / "artisan").is_file():
        return {"provider": "rules", "note": "Laravel root not found", "items": []}
    code = source_files(root)
    result = scan(site, sites)
    static = [
        i for i in result["items"]
        if i["area"] in ("MAIL", "REG", "PAY") and i["level"] in ("error", "warn")
    ]
    return doctor_ai.analyze(ENV_FILE, static, analysis_files(code), result["version"])