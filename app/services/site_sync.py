import threading
from datetime import datetime, timezone

from fastapi import BackgroundTasks
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.models import Project, ProjectTest, TestCase
from app.schemas.pointers import (
    CAPTCHA_FEATURE_POINTERS,
    LIVE_CAPTCHA_GROUPS,
    LIVE_CAPTCHA_SUBMITS,
    MAIL_POINTERS,
    PRODUCTION_ALLOWED,
    feature_for,
    group_of,
    is_manual,
    is_pointer,
)
from app.schemas.site import FEATURE_PATHS
from app.services import activity
from app.services import discover as discovery
from app.services import settings as settings_service
from app.services.site_config import ensure_register, site_errors

AUTO = "auto: "
MAIL_MISSING = "mail inbox (IMAP or Mailpit) is not set up"
PAGE_FEATURES = ("register", "login", "forgot", "contact", "cart")
FORM_KINDS = ("login", "register", "forgot", "contact")
CAPTCHA_ORDER = ("register", "login", "contact", "forgot")
SECTION_KEYS = {"paths", "selectors"}
MANAGED_KEYS = {"locked", "features", "paths", "selectors"}

_guard = threading.Lock()
_running: set[int] = set()
_pending: dict[int, dict] = {}


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def mail_ready(cfg: dict) -> bool:
    mail = cfg.get("mail") or {}
    provider = mail.get("provider")
    if provider == "mailpit":
        return bool(mail.get("api_url"))
    if provider == "imap":
        return bool(mail.get("host") and mail.get("user"))
    return False


def live_captcha_forms(cfg: dict) -> set[str]:
    captcha = cfg.get("captcha")
    if not captcha or captcha.get("test_mode", True):
        return set()
    if "live" in captcha:
        return set(captcha["live"])
    return set(captcha.get("forms") or CAPTCHA_ORDER)


def unavailable(feature: str, cfg: dict) -> str | None:
    paths = cfg.get("paths") or {}
    if feature in FEATURE_PATHS:
        if not all(key in paths for key in FEATURE_PATHS[feature]):
            return f"{feature} page was not found on the site"
        if feature == "payment" and not cfg.get("payment"):
            return "payment settings are missing"
        return None
    if feature == "verify":
        if not mail_ready(cfg):
            return MAIL_MISSING
        if "register" not in paths:
            return "register page was not found on the site"
        return None
    if feature == "captcha":
        return None if cfg.get("captcha") else "no captcha was detected on the site"
    return None


def blocker(code: str, cfg: dict, env: str) -> tuple[str, str] | None:
    if not is_pointer(code):
        return "format", f"{code} is not a valid pointer code"
    group = group_of(code)
    if env == "production" and code not in PRODUCTION_ALLOWED:
        return "env", "not allowed on production"
    feature = feature_for(code)
    if feature:
        reason = unavailable(feature, cfg)
        if reason:
            return "feature", reason
    if code in CAPTCHA_FEATURE_POINTERS:
        reason = unavailable("captcha", cfg)
        if reason:
            return "feature", reason
    if code in MAIL_POINTERS and not mail_ready(cfg):
        return "mail", MAIL_MISSING
    for form in live_captcha_forms(cfg):
        if code in LIVE_CAPTCHA_SUBMITS.get(form, ()) or group in LIVE_CAPTCHA_GROUPS.get(form, ()):
            return "captcha", f"{form} captcha uses live keys, put the test keys on staging"
    return None


def user_edit_locks(origin: dict, edited: dict) -> set[str]:
    locks: set[str] = set()
    for section in SECTION_KEYS:
        before, after = origin.get(section) or {}, edited.get(section) or {}
        for key, value in after.items():
            if before.get(key) != value:
                locks.add(f"{section}.{key}")
    for key, value in edited.items():
        if key in MANAGED_KEYS or key.startswith("_"):
            continue
        if origin.get(key) != value:
            locks.add(key)
    for key in ("captcha", "mail", "payment"):
        if key in origin and key not in edited:
            locks.add(key)
    return locks


def merge_discovery(cfg: dict, result: dict | None, reset: bool, locked: set[str]) -> None:
    paths, selectors = dict(cfg.get("paths") or {}), dict(cfg.get("selectors") or {})
    if reset:
        paths = {k: v for k, v in paths.items() if k == "home" or f"paths.{k}" in locked}
        selectors = {k: v for k, v in selectors.items() if f"selectors.{k}" in locked}
        if "captcha" not in locked:
            cfg.pop("captcha", None)
    if result:
        paths = {k: v for k, v in paths.items() if k == "home" or v != "/" or f"paths.{k}" in locked}
        for kind in FORM_KINDS:
            if f"{kind}_form" in result["selectors"]:
                selectors = {
                    k: v for k, v in selectors.items()
                    if not k.startswith(f"{kind}_") or f"selectors.{k}" in locked
                }
        paths.update({k: v for k, v in result["paths"].items() if f"paths.{k}" not in locked})
        selectors.update({k: v for k, v in result["selectors"].items() if f"selectors.{k}" not in locked})
        if "captcha" not in locked:
            found = result["captcha"]
            if found:
                order = [k for k in CAPTCHA_ORDER if k in found]
                cfg["captcha"] = {
                    "type": found[order[0]]["type"],
                    "test_mode": all(found[k]["test_key"] for k in order),
                    "forms": order,
                    "live": [k for k in order if not found[k]["test_key"]],
                }
            else:
                cfg.pop("captcha", None)
    cfg["paths"], cfg["selectors"] = paths, selectors


def apply_mail(db: Session, cfg: dict, env: str, locked: set[str]) -> None:
    if "mail" in locked or env != "staging":
        return
    values = settings_service.load(db)
    mode = values["mail_mode"].strip().lower()
    host, user, password = values["imap_host"].strip(), values["imap_user"].strip(), values["imap_password"]
    url = values["mailpit_api_url"].strip()
    if mode in ("", "imap") and host and user and password:
        cfg["mail"] = {"provider": "imap", "host": host, "user": user}
    elif mode == "mailpit" and url:
        cfg["mail"] = {"provider": "mailpit", "api_url": url}
    elif not mail_ready(cfg):
        cfg.pop("mail", None)


def apply_sync(db: Session, project: Project, result: dict | None = None, reset: bool = False, new: bool = False) -> dict:
    attached = ensure_register(db, project)
    cfg = dict(project.config or {})
    locked = set(cfg.get("locked", []))
    merge_discovery(cfg, result, reset, locked)
    apply_mail(db, cfg, project.env, locked)
    if result is not None:
        if result.get("flow"):
            cfg["_flow"] = {**result["flow"], "scanned_at": now()}
        else:
            cfg.pop("_flow", None)

    rows = db.execute(
        select(ProjectTest, TestCase)
        .join(TestCase, TestCase.id == ProjectTest.test_case_id)
        .where(ProjectTest.project_id == project.id)
        .order_by(TestCase.id)
    ).all()

    if new and not any(row.applicable for row, _ in rows):
        for row, case in rows:
            if not (case.is_active and case.priority == "P0") or is_manual(case.code):
                continue
            problem = blocker(case.code, cfg, project.env)
            if problem is None or problem[0] in ("captcha", "mail"):
                row.applicable = True
                row.status = "todo"

    wanted = set(cfg.get("features") or [])
    wanted |= {feature for feature in PAGE_FEATURES if feature in (cfg.get("paths") or {})}
    if cfg.get("captcha"):
        wanted.add("captcha")
    for row, case in rows:
        if row.applicable:
            feature = feature_for(case.code)
            if feature:
                wanted.add(feature)
            if case.code in CAPTCHA_FEATURE_POINTERS:
                wanted.add("captcha")
    cfg["features"] = sorted(feature for feature in wanted if unavailable(feature, cfg) is None)

    blocked = 0
    bad_codes: list[str] = []
    for row, case in rows:
        auto_blocked = row.status == "blocked" and (row.notes or "").startswith(AUTO)
        if not row.applicable:
            if auto_blocked:
                row.status, row.notes = "skipped", None
            continue
        problem = blocker(case.code, cfg, project.env)
        if problem and problem[0] == "format":
            bad_codes.append(case.code)
        if problem:
            if row.status != "blocked" or auto_blocked:
                row.status, row.notes = "blocked", (AUTO + problem[1])[:255]
            blocked += 1
        elif auto_blocked:
            row.status, row.notes = "todo", None
        elif row.status == "blocked":
            blocked += 1

    project.config = cfg
    db.commit()

    errors = site_errors(db, project)
    found = sorted((result or {}).get("paths", {}))
    message = f"Scanned the site and found: {', '.join(found) or 'no pages'}." if result is not None else "Recalculated features and pointers."
    notes = list((result or {}).get("notes", []))
    if attached:
        notes.append(f"pointers: attached {attached} new test case(s) to this site")
    if bad_codes:
        notes.append("pointers: invalid code(s) in the test_cases table: " + ", ".join(bad_codes))
    sync = {
        "status": "attention" if errors else "ok",
        "finished_at": now(),
        "message": message,
        "notes": notes,
        "errors": errors,
        "blocked": blocked,
    }
    project.config = {**cfg, "_sync": sync}
    db.commit()
    return sync


def set_state(project_id: int, **fields) -> None:
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        if project is None:
            return
        cfg = dict(project.config or {})
        cfg["_sync"] = {**(cfg.get("_sync") or {}), **fields}
        project.config = cfg
        db.commit()


def run_once(project_id: int, rediscover: bool, reset: bool, new: bool) -> None:
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        if project is None:
            return
        base = project.base_url.rstrip("/")
        cfg = project.config or {}
        locked = set(cfg.get("locked", []))
        locked_paths = {k: v for k, v in (cfg.get("paths") or {}).items() if f"paths.{k}" in locked}
        hints = discovery.build_hints(project)
    set_state(project_id, status="running", started_at=now(), message="Scanning the site" if rediscover else "Updating pointers")
    result, failure = None, None
    if rediscover:
        try:
            result = discovery.discover_site(base, locked_paths, hints)
        except Exception as exc:
            failure = f"Scan failed: {type(exc).__name__}: {exc}"
    with SessionLocal() as db:
        project = db.get(Project, project_id)
        if project is None:
            return
        sync = apply_sync(db, project, result, reset=reset, new=new)
    if failure:
        set_state(project_id, status="failed", message=failure)
        activity.record(
            None,
            "project.scan_failed",
            "project",
            project_id,
            project_id=project_id,
            actor_name="system",
            reason=activity.clip(failure, 200),
        )
    elif rediscover:
        activity.record(
            None,
            "project.scanned",
            "project",
            project_id,
            project_id=project_id,
            actor_name="system",
            status=sync["status"],
            pages=", ".join(sorted((result or {}).get("paths", {}))) or "none",
            blocked=sync["blocked"],
            errors=len(sync["errors"]),
        )


def sync_project(project_id: int, rediscover: bool = True, reset: bool = False, new: bool = False) -> None:
    options = {"rediscover": rediscover, "reset": reset, "new": new}
    with _guard:
        if project_id in _running:
            queued = _pending.get(project_id, {})
            _pending[project_id] = {key: queued.get(key, False) or options[key] for key in options}
            return
        _running.add(project_id)
    while options is not None:
        try:
            run_once(project_id, **options)
        except Exception as exc:
            set_state(project_id, status="failed", message=f"Sync failed: {type(exc).__name__}: {exc}")
            activity.record(
                None,
                "project.scan_failed",
                "project",
                project_id,
                project_id=project_id,
                actor_name="system",
                reason=activity.clip(f"{type(exc).__name__}: {exc}", 200),
            )
        with _guard:
            options = _pending.pop(project_id, None)
            if options is None:
                _running.discard(project_id)


def queue_sync(db: Session, project: Project, background: BackgroundTasks, rediscover: bool = True, reset: bool = False, new: bool = False) -> None:
    cfg = dict(project.config or {})
    cfg["_sync"] = {
        **(cfg.get("_sync") or {}),
        "status": "queued",
        "queued_at": now(),
        "message": "Waiting to scan the site" if rediscover else "Updating pointers",
    }
    project.config = cfg
    db.commit()
    background.add_task(sync_project, project.id, rediscover, reset, new)