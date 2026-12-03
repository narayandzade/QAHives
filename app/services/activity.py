import json
import logging
import re
from datetime import timedelta
from typing import Any

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.network import client_ip
from app.models.activity import Activity
from app.models.project import Project
from app.models.run import Run, RunResult
from app.services import auth as auth_svc

log = logging.getLogger("qahives.activity")

ACTOR_LIMIT = 120
IP_LIMIT = 45
DETAIL_LIMIT = 4000
PREVIEW_LIMIT = 1000
PURGE_CHUNK = 5000
REPORT_ID = re.compile(r"^\d{8}-\d{6}$")

LABELS = {
    "run.started": "Started run",
    "run.finished": "Run finished",
    "run.failed": "Run failed to complete",
    "run.stopped": "Stopped run",
    "run.remark": "Edited run remark",
    "run.emailed": "Emailed report",
    "run.exported": "Exported report",
    "auth.login": "Signed in",
    "auth.login_failed": "Failed sign-in",
    "auth.logout": "Signed out",
    "project.created": "Created project",
    "project.updated": "Updated project",
    "project.toggled": "Changed project status",
    "project.deleted": "Deleted project",
    "project.scanned": "Site scan finished",
    "project.scan_failed": "Site scan failed",
    "testcase.created": "Created test case",
    "testcase.updated": "Updated test case",
    "testcase.toggled": "Changed test case status",
    "testcase.deleted": "Deleted test case",
    "user.created": "Created user",
    "user.updated": "Updated user",
    "user.toggled": "Changed user status",
    "user.deleted": "Deleted user",
    "settings.updated": "Updated settings",
    "doctor.scanned": "Ran doctor scan",
    "doctor.applied": "Applied doctor fixes",
    "doctor.rolled_back": "Rolled back doctor fixes",
    "activity.purged": "Cleared activity log",
}

TONES = {
    "run.started": "primary",
    "run.finished": "success",
    "run.failed": "danger",
    "run.stopped": "warning",
    "auth.login_failed": "danger",
    "project.deleted": "danger",
    "project.scanned": "success",
    "project.scan_failed": "danger",
    "testcase.deleted": "danger",
    "user.deleted": "danger",
    "settings.updated": "info",
    "doctor.scanned": "info",
    "doctor.applied": "success",
    "doctor.rolled_back": "warning",
    "activity.purged": "warning",
}

ENTITY_LINKS = {
    "run": "/runs/{id}",
    "project": "/projects/{id}/edit",
    "testcase": "/activity/tests/{id}",
    "test": "/activity/tests/{id}",
}


def who(user: Any, actor_name: str | None = None) -> tuple[int | None, str]:
    if actor_name:
        return None, str(actor_name)[:ACTOR_LIMIT]
    if user is None:
        return None, "system"
    account: Any = user
    name = getattr(account, "full_name", None) or getattr(account, "username", None) or "system"
    return getattr(account, "id", None), str(name)[:ACTOR_LIMIT]


def clip(value: Any, limit: int = 120) -> str:
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def dump(detail: dict[str, Any]) -> str | None:
    if not detail:
        return None
    text = json.dumps(detail, default=str, ensure_ascii=False)
    if len(text) > DETAIL_LIMIT:
        text = json.dumps({"truncated": True, "preview": text[:PREVIEW_LIMIT]}, ensure_ascii=False)
    return text


def parse_detail(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def changes(before: dict[str, Any], after: dict[str, Any], secret: tuple[str, ...] = ()) -> dict[str, str]:
    out: dict[str, str] = {}
    for key, new in after.items():
        old = before.get(key)
        if old == new:
            continue
        out[key] = "changed" if key in secret else f"{clip(old, 60)} -> {clip(new, 60)}"
    return out


def record(
    request: Any,
    action: str,
    entity_type: str,
    entity_id: int | None = None,
    project_id: int | None = None,
    actor: Any = None,
    actor_name: str | None = None,
    **detail: Any,
) -> None:
    try:
        user = actor if actor is not None else getattr(getattr(request, "state", None), "user", None)
        user_id, name = who(user, actor_name)
        ip = client_ip(request)
        gen = get_db()
        db = next(gen)
        try:
            db.add(
                Activity(
                    user_id=user_id,
                    actor=name,
                    action=action,
                    entity_type=entity_type,
                    entity_id=entity_id,
                    project_id=project_id,
                    detail=dump(detail),
                    ip=ip[:IP_LIMIT] if ip else None,
                )
            )
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            gen.close()
    except Exception:
        log.exception("Failed to record activity %s (%s #%s)", action, entity_type, entity_id)


def href(action: str, entity_type: str, entity_id: int | None, detail: dict[str, Any] | None = None) -> str:
    if action.startswith("doctor."):
        report = str((detail or {}).get("report", ""))
        return f"/doctor/reports/{report}" if REPORT_ID.match(report) else ""
    if not entity_id:
        return ""
    if action.startswith("auth.") or action.endswith(".deleted"):
        return ""
    pattern = ENTITY_LINKS.get(entity_type)
    return pattern.format(id=entity_id) if pattern else ""


def row(item: Any, projects: dict[int, str]) -> dict[str, Any]:
    entry: Any = item
    detail = parse_detail(entry.detail)
    summary = ", ".join(f"{key}: {value}" for key, value in detail.items() if value not in (None, ""))
    return {
        "id": entry.id,
        "actor": entry.actor,
        "action": entry.action,
        "label": LABELS.get(entry.action, entry.action),
        "tone": TONES.get(entry.action, "secondary"),
        "entity": f"{entry.entity_type} #{entry.entity_id}" if entry.entity_id else entry.entity_type,
        "href": href(entry.action, entry.entity_type, entry.entity_id, detail),
        "project": projects.get(entry.project_id, ""),
        "summary": summary,
        "ip": entry.ip or "",
        "ago": auth_svc.ago(entry.created_at),
        "when": entry.created_at.strftime("%d %b %Y, %H:%M") + " UTC",
    }


def project_names(db: Session) -> dict[int, str]:
    return {pid: name for pid, name in db.query(Project.id, Project.name).all()}


def page(
    db: Session,
    user_id: int = 0,
    action: str = "",
    project_id: int = 0,
    page_no: int = 1,
    per_page: int = 25,
) -> tuple[list[dict[str, Any]], int, int, int]:
    query = db.query(Activity)
    if user_id:
        query = query.filter(Activity.user_id == user_id)
    if action:
        query = query.filter(Activity.action == action)
    if project_id:
        query = query.filter(Activity.project_id == project_id)
    total = query.count()
    pages = max(1, -(-total // per_page))
    page_no = min(max(1, page_no), pages)
    items = (
        query.order_by(Activity.created_at.desc(), Activity.id.desc())
        .offset((page_no - 1) * per_page)
        .limit(per_page)
        .all()
    )
    projects = project_names(db)
    return [row(item, projects) for item in items], total, page_no, pages


def starters(db: Session, run_ids: Any) -> dict[int, str]:
    ids = list(run_ids)
    if not ids:
        return {}
    rows = (
        db.query(Activity.entity_id, Activity.actor)
        .filter(Activity.action == "run.started", Activity.entity_type == "run", Activity.entity_id.in_(ids))
        .all()
    )
    return {run_id: actor for run_id, actor in rows if run_id is not None}


def purge(db: Session, days: int | None) -> int:
    cutoff = None if days is None else auth_svc.now() - timedelta(days=days)
    removed = 0
    while True:
        query = db.query(Activity.id)
        if cutoff is not None:
            query = query.filter(Activity.created_at < cutoff)
        ids = [item_id for (item_id,) in query.order_by(Activity.id).limit(PURGE_CHUNK).all()]
        if not ids:
            break
        db.query(Activity).filter(Activity.id.in_(ids)).delete(synchronize_session=False)
        db.commit()
        removed += len(ids)
    return removed


def test_history(db: Session, case_id: int, limit: int = 50) -> tuple[list[dict[str, Any]], dict[str, int]]:
    rows = (
        db.query(RunResult, Run, Activity.actor)
        .join(Run, Run.id == RunResult.run_id)
        .outerjoin(
            Activity,
            and_(Activity.entity_type == "run", Activity.entity_id == Run.id, Activity.action == "run.started"),
        )
        .filter(RunResult.test_case_id == case_id)
        .order_by(Run.id.desc())
        .limit(limit)
        .all()
    )
    projects = project_names(db)
    history: list[dict[str, Any]] = []
    for result, run, actor in rows:
        res: Any = result
        run_row: Any = run
        started = run_row.started_at or run_row.queued_at
        history.append(
            {
                "run_id": run_row.id,
                "project": projects.get(run_row.project_id, ""),
                "status": str(res.status or "").lower(),
                "browser": res.browser or "",
                "duration": f"{(res.duration_ms or 0) / 1000:.1f}s",
                "error": res.error_message or "",
                "actor": actor or "system",
                "ago": auth_svc.ago(started),
                "when": started.strftime("%d %b %Y, %H:%M") + " UTC" if started else "",
            }
        )
    summary = {
        "total": len(history),
        "passed": sum(1 for item in history if item["status"] in ("passed", "pass")),
        "failed": sum(1 for item in history if item["status"] in ("failed", "fail", "error")),
        "people": len({item["actor"] for item in history}),
    }
    return history, summary