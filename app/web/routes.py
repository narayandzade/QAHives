from collections import Counter
from datetime import datetime, timedelta
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, Request
from fastapi.responses import HTMLResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Project, ProjectTest, Run, RunResult
from app.services import settings as settings_service
from app.web.templating import templates

router = APIRouter()

AUTO_PREFIX = "auto: "
FAILED_STATUSES = ("failed", "error")
ACTIVE_STATUSES = ("queued", "running")


def ago(moment: datetime | None) -> str:
    if moment is None:
        return "never"
    seconds = int((datetime.now() - moment).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60}m ago"
    if seconds < 86400:
        return f"{seconds // 3600}h ago"
    return f"{seconds // 86400}d ago"


def duration(run: Run) -> str:
    if run.started_at is None:
        return "—"
    end = run.finished_at or datetime.now()
    seconds = max(0, int((end - run.started_at).total_seconds()))
    minutes, rest = divmod(seconds, 60)
    return f"{minutes}m {rest:02d}s" if minutes else f"{rest}s"


def host_of(url: str | None) -> str:
    if not url:
        return ""
    parsed = urlparse(url if "//" in url else f"//{url}")
    return (parsed.netloc + parsed.path).rstrip("/") or url


def percent(part: int, total: int) -> float:
    return round(part / total * 100, 1) if total else 0


def pass_tone(rate: int | None) -> str:
    if rate is None:
        return "none"
    if rate >= 90:
        return "good"
    if rate >= 70:
        return "warn"
    return "bad"


def run_row(run: Run, project: Project | None) -> dict:
    summary = run.summary or {}
    passed = summary.get("passed", 0)
    failed = summary.get("failed", 0) + summary.get("error", 0)
    skipped = summary.get("skipped", 0)
    total = summary.get("total", 0) or (passed + failed + skipped)
    return {
        "id": run.id,
        "project_id": run.project_id,
        "project_name": project.name if project else "Deleted project",
        "url": project.base_url if project else "",
        "host": host_of(project.base_url) if project else "",
        "status": run.status,
        "total": total,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "pass_pct": percent(passed, total),
        "fail_pct": percent(failed, total),
        "skip_pct": percent(skipped, total),
        "p0_failed": summary.get("p0_failed", 0),
        "when": ago(run.finished_at or run.started_at or run.queued_at),
        "duration": duration(run),
    }


def setup_checks(db: Session) -> list[dict]:
    values = settings_service.load(db)
    mail_mode = (values.get("mail_mode") or "").strip().lower()
    mailbox = bool(values.get("imap_host") and values.get("imap_user") and values.get("imap_password")) or bool(
        mail_mode == "mailpit" and values.get("mailpit_api_url")
    )
    return [
        {"label": "Common login", "hint": "Email and password used on every site", "ok": bool(values.get("login_email") and values.get("login_password"))},
        {"label": "Register and contact email", "hint": "Address used in the forms", "ok": bool(values.get("form_email"))},
        {"label": "Notification inbox", "hint": "Where contact mail is delivered", "ok": bool(values.get("contact_notify_to"))},
        {"label": "Mailbox for email tests", "hint": "IMAP or Mailpit access", "ok": mailbox},
    ]


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def dashboard(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    now = datetime.now()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_ago = now - timedelta(days=7)

    projects = list(db.scalars(select(Project).order_by(Project.name)))
    by_id = {project.id: project for project in projects}

    latest_ids = select(func.max(Run.id)).group_by(Run.project_id).scalar_subquery()
    latest = {run.project_id: run for run in db.scalars(select(Run).where(Run.id.in_(latest_ids)))}

    blocked_rows = db.execute(
        select(ProjectTest.project_id, ProjectTest.notes).where(
            ProjectTest.applicable.is_(True), ProjectTest.status == "blocked"
        )
    ).all()
    blocked_count: Counter = Counter()
    reasons: Counter = Counter()
    for project_id, notes in blocked_rows:
        blocked_count[project_id] += 1
        reason = (notes or "blocked").removeprefix(AUTO_PREFIX).strip() or "blocked"
        reasons[reason] += 1

    outcome_rows = db.execute(
        select(RunResult.status, func.count())
        .join(Run, Run.id == RunResult.run_id)
        .where(Run.queued_at >= week_ago)
        .group_by(RunResult.status)
    ).all()
    outcomes = {status: count for status, count in outcome_rows}
    counted = sum(count for status, count in outcomes.items() if status != "skipped")
    good = outcomes.get("passed", 0) + outcomes.get("flaky", 0)
    pass_rate = round(good / counted * 100) if counted else None

    runs_today = db.scalar(select(func.count()).select_from(Run).where(Run.queued_at >= today)) or 0
    active_runs = db.scalar(select(func.count()).select_from(Run).where(Run.status.in_(ACTIVE_STATUSES))) or 0

    cards = []
    for project in projects:
        run = latest.get(project.id)
        cards.append(
            {
                "id": project.id,
                "name": project.name,
                "slug": project.slug,
                "env": project.env,
                "stack": project.stack,
                "is_active": project.is_active,
                "base_url": project.base_url,
                "host": host_of(project.base_url),
                "blocked": blocked_count.get(project.id, 0),
                "run": run_row(run, project) if run else None,
            }
        )

    failing = [card for card in cards if card["run"] and card["run"]["status"] in FAILED_STATUSES]
    recent = [run_row(run, by_id.get(run.project_id)) for run in db.scalars(select(Run).order_by(Run.id.desc()).limit(8))]
    checks = setup_checks(db)
    checks_ok = sum(1 for check in checks if check["ok"])

    context = {
        "active": "dashboard",
        "stats": {
            "projects": len(projects),
            "active_projects": sum(1 for project in projects if project.is_active),
            "runs_today": runs_today,
            "active_runs": active_runs,
            "pass_rate": pass_rate,
            "pass_tone": pass_tone(pass_rate),
            "results_week": counted,
            "failing": len(failing),
            "blocked": sum(blocked_count.values()),
        },
        "projects": cards,
        "failing": failing,
        "recent": recent,
        "checks": checks,
        "checks_ok": checks_ok,
        "checks_pct": round(checks_ok / len(checks) * 100) if checks else 0,
        "blockers": reasons.most_common(4),
    }
    return templates.TemplateResponse(request, "dashboard.html", context)