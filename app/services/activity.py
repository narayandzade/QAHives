import json
import logging
from typing import Any

from sqlalchemy import and_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.activity import Activity
from app.models.project import Project
from app.models.run import Run, RunResult
from app.services import auth as auth_svc

log = logging.getLogger("qahives.activity")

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
}

ENTITY_LINKS = {
    "run": "/runs/{id}",
    "project": "/projects/{id}/edit",
    "testcase": "/activity/tests/{id}",
    "test": "/activity/tests/{id}",
}


def who(user, actor_name=None):
    if actor_name:
        return None, str(actor_name)[:120]
    if user is None:
        return None, "system"
    account: Any = user
    name = getattr(account, "full_name", None) or getattr(account, "username", None) or "system"
    return getattr(account, "id", None), str(name)[:120]


def client_ip(request):
    if request is None:
        return None
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()[:45]
    client = request.client
    return client.host[:45] if client else None


def clip(value, limit=120):
    text = str(value)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def dump(detail):
    if not detail:
        return None
    text = json.dumps(detail, default=str, ensure_ascii=False)
    if len(text) > 4000:
        text = json.dumps({"truncated": True, "preview": text[:1000]}, ensure_ascii=False)
    return text


def changes(before: dict, after: dict, secret=()):
    """Return {field: 'old -> new'} for fields that differ.
    Fields listed in `secret` are reported as 'changed' without values."""
    out = {}
    for key, new in after.items():
        old = before.get(key)
        if old == new:
            continue
        out[key] = "changed" if key in secret else f"{clip(old, 60)} -> {clip(new, 60)}"
    return out


def record(request, action, entity_type, entity_id=None, project_id=None, actor=None, actor_name=None, **detail):
    """Write one activity row in its own DB session.
    Safe from request handlers and from the background worker (request=None). Never raises."""
    try:
        user = actor if actor is not None else getattr(getattr(request, "state", None), "user", None)
        user_id, name = who(user, actor_name)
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
                    ip=client_ip(request),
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


def href(action, entity_type, entity_id):
    if not entity_id:
        return ""
    if action.startswith("auth.") or action.endswith(".deleted"):
        return ""
    pattern = ENTITY_LINKS.get(entity_type)
    return pattern.format(id=entity_id) if pattern else ""


def row(item, projects):
    entry: Any = item
    try:
        detail = json.loads(entry.detail) if entry.detail else {}
    except ValueError:
        detail = {}
    summary = ", ".join(f"{key}: {value}" for key, value in detail.items() if value not in (None, ""))
    return {
        "id": entry.id,
        "actor": entry.actor,
        "action": entry.action,
        "label": LABELS.get(entry.action, entry.action),
        "tone": TONES.get(entry.action, "secondary"),
        "entity": f"{entry.entity_type} #{entry.entity_id}" if entry.entity_id else entry.entity_type,
        "href": href(entry.action, entry.entity_type, entry.entity_id),
        "project": projects.get(entry.project_id, ""),
        "summary": summary,
        "ip": entry.ip or "",
        "ago": auth_svc.ago(entry.created_at),
        "when": entry.created_at.strftime("%d %b %Y, %H:%M") + " UTC",
    }


def project_names(db: Session):
    return {pid: name for pid, name in db.query(Project.id, Project.name).all()}


def page(db: Session, user_id=0, action="", project_id=0, page_no=1, per_page=25):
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


def starters(db: Session, run_ids):
    ids = list(run_ids)
    if not ids:
        return {}
    rows = (
        db.query(Activity.entity_id, Activity.actor)
        .filter(Activity.action == "run.started", Activity.entity_type == "run", Activity.entity_id.in_(ids))
        .all()
    )
    return {run_id: actor for run_id, actor in rows}


def test_history(db: Session, case_id, limit=50):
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
    history = []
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