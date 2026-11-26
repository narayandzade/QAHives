import shutil
from datetime import datetime
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import Project, Run, RunResult, TestCase
from app.services import activity, export, mailer
from app.services import settings as settings_service
from app.services.report import Report, build_report
from app.services.site_config import SiteInvalidError, ensure_register, run_payload
from app.services.worker import current_test, read_results, request_stop, run_dir
from app.web.templating import templates

router = APIRouter(include_in_schema=False)

ACTIVE = ("queued", "running")
NO_CACHE = {"Cache-Control": "no-store"}


def get_run_or_404(db: Session, run_id: int) -> Run:
    run = db.get(Run, run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="Run not found")
    return run


def finished_report(db: Session, run: Run) -> Report:
    if run.status in ACTIVE:
        raise HTTPException(status_code=409, detail="Run is still in progress")
    report = build_report(db, run.id)
    if report is None:
        raise HTTPException(status_code=404, detail="Report not found")
    return report


def notify(path: str, message: str, kind: str = "success") -> RedirectResponse:
    return RedirectResponse(f"{path}?{urlencode({'toast': message, 'toast_type': kind})}", status_code=303)


def wants_json(request: Request) -> bool:
    return "application/json" in request.headers.get("accept", "")


def page_url(run_id: int) -> str | None:
    try:
        value = (run_dir(run_id) / "live" / "url.txt").read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return value or None


def result_rows(db: Session, run: Run) -> list[dict]:
    if run.status in ACTIVE:
        cases = {case.code: case for case in db.scalars(select(TestCase))}
        rows = []
        for item in read_results(run_dir(run.id)):
            case = cases.get(item["tid"])
            rows.append(
                {
                    "code": item["tid"],
                    "title": case.title if case else "",
                    "priority": case.priority if case else "",
                    "browser": item.get("browser", "chromium"),
                    "outcome": item["outcome"],
                    "duration_ms": item.get("duration_ms", 0),
                    "error": item.get("error"),
                }
            )
        return rows
    stored = db.execute(
        select(RunResult, TestCase)
        .join(TestCase, TestCase.id == RunResult.test_case_id)
        .where(RunResult.run_id == run.id)
        .order_by(RunResult.id)
    ).all()
    return [
        {
            "code": case.code,
            "title": case.title,
            "priority": case.priority,
            "browser": result.browser,
            "outcome": result.status,
            "duration_ms": result.duration_ms,
            "error": result.error_message,
        }
        for result, case in stored
    ]


@router.post("/projects/{project_id}/run")
def start_run(request: Request, project_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    active = db.scalar(
        select(Run).where(Run.project_id == project.id, Run.status.in_(ACTIVE)).order_by(Run.id.desc()).limit(1)
    )
    if active is not None:
        return notify(f"/runs/{active.id}", "A run is already in progress for this project.", "info")

    ensure_register(db, project)
    try:
        run_payload(db, project)
    except SiteInvalidError:
        return notify(f"/projects/{project.id}/edit", "Fix the config before running this project.", "warning")

    run = Run(project_id=project.id, trigger_type="manual", scope={}, status="queued")
    db.add(run)
    db.flush()
    shutil.rmtree(run_dir(run.id), ignore_errors=True)
    db.commit()
    activity.record(
        request, "run.started", "run", run.id, project_id=project.id, project=project.name, trigger="manual"
    )
    return notify(f"/runs/{run.id}", f"Run #{run.id} started for {project.name}.")


@router.post("/runs/{run_id}/stop")
def stop_run(request: Request, run_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    run = get_run_or_404(db, run_id)
    if run.status == "queued":
        result = db.execute(
            update(Run)
            .where(Run.id == run_id, Run.status == "queued")
            .values(status="cancelled", finished_at=datetime.now(), log="Stopped by user", summary={"stopped": True})
        )
        db.commit()
        db.refresh(run)
        if result.rowcount == 1:
            activity.record(request, "run.stopped", "run", run_id, project_id=run.project_id, stage="queued")
    if run.status in ACTIVE:
        request_stop(run_id)
        activity.record(request, "run.stopped", "run", run_id, project_id=run.project_id, stage="running")
        return notify(f"/runs/{run_id}", "Stop requested. The run will end shortly.", "warning")
    if run.status == "cancelled":
        return notify(f"/runs/{run_id}", "Run stopped.", "warning")
    return notify(f"/runs/{run_id}", "This run has already finished.", "info")


@router.get("/runs", response_class=HTMLResponse)
def list_runs(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    rows = db.execute(
        select(Run, Project).join(Project, Project.id == Run.project_id).order_by(Run.id.desc()).limit(100)
    ).all()
    items = [{"run": run, "project": project} for run, project in rows]
    return templates.TemplateResponse(request, "runs.html", {"active": "runs", "items": items})


@router.get("/runs/{run_id}", response_class=HTMLResponse)
def run_detail(request: Request, run_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    run = get_run_or_404(db, run_id)
    project = db.get(Project, run.project_id)
    smtp = settings_service.smtp_config(db)
    context = {
        "active": "runs",
        "run": run,
        "project": project,
        "mail_ready": bool(smtp["host"] and smtp["sender"]),
        "formats": list(export.FORMATS),
    }
    return templates.TemplateResponse(request, "run_detail.html", context)


@router.get("/runs/{run_id}/export/{fmt}")
def export_report(request: Request, run_id: int, fmt: str, db: Session = Depends(get_db)) -> Response:
    if fmt not in export.FORMATS:
        raise HTTPException(status_code=404, detail="Unknown report format")
    run = get_run_or_404(db, run_id)
    filename, media_type, data = export.render(finished_report(db, run), fmt)
    activity.record(request, "run.exported", "run", run.id, project_id=run.project_id, format=fmt)
    return Response(
        data,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"', **NO_CACHE},
    )


@router.post("/runs/{run_id}/remark")
def save_remark(
    request: Request, run_id: int, remark: str = Form(""), db: Session = Depends(get_db)
) -> RedirectResponse:
    run = get_run_or_404(db, run_id)
    previous = run.remark
    run.remark = remark.strip() or None
    db.commit()
    if run.remark != previous:
        activity.record(
            request,
            "run.remark",
            "run",
            run.id,
            project_id=run.project_id,
            remark=activity.clip(run.remark or "(cleared)"),
        )
    return notify(f"/runs/{run_id}", "Remark saved.")


@router.post("/runs/{run_id}/email")
def email_report(
    request: Request,
    run_id: int,
    recipients: str = Form(""),
    formats: list[str] = Form(default=[]),
    db: Session = Depends(get_db),
) -> Response:
    run = get_run_or_404(db, run_id)
    report = finished_report(db, run)
    try:
        sent = mailer.send_report(db, report, recipients, formats)
    except mailer.MailError as exc:
        if wants_json(request):
            return JSONResponse({"ok": False, "message": str(exc)}, status_code=400, headers=NO_CACHE)
        return notify(f"/runs/{run_id}", str(exc), "error")
    activity.record(
        request, "run.emailed", "run", run.id, project_id=run.project_id, to=", ".join(sent), formats=formats
    )
    message = f"Report emailed to {', '.join(sent)}."
    if wants_json(request):
        return JSONResponse({"ok": True, "message": message}, headers=NO_CACHE)
    return notify(f"/runs/{run_id}", message)


@router.get("/runs/{run_id}/live", response_class=HTMLResponse)
def run_live(request: Request, run_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    run = get_run_or_404(db, run_id)
    return templates.TemplateResponse(request, "run_live.html", {"run": run})


@router.get("/runs/{run_id}/frame")
def run_frame(run_id: int) -> Response:
    path = run_dir(run_id) / "live" / "latest.jpg"
    if not path.exists():
        return Response(status_code=404, headers=NO_CACHE)
    return FileResponse(path, media_type="image/jpeg", headers=NO_CACHE)


@router.get("/runs/{run_id}/state")
def run_state(run_id: int, db: Session = Depends(get_db)) -> JSONResponse:
    run = get_run_or_404(db, run_id)
    current = None
    if run.status == "running":
        event = current_test(run_dir(run.id))
        if event:
            case = db.scalar(select(TestCase).where(TestCase.code == event["tid"]))
            current = {"code": event["tid"], "title": case.title if case else ""}
    payload = {
        "status": run.status,
        "queued_at": run.queued_at.isoformat() if run.queued_at else None,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "summary": run.summary or {},
        "log": run.log if run.status not in ACTIVE else None,
        "current": current,
        "page_url": page_url(run.id),
        "results": result_rows(db, run),
    }
    return JSONResponse(payload, headers=NO_CACHE)