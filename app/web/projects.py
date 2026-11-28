import json
import re
import shutil
from urllib.parse import urlencode, urlparse

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import ENVS, STACKS, Project, ProjectTest, Run, TestCase
from app.schemas.site import config_template
from app.services import activity
from app.services.groups import group_titles
from app.services.site_config import ensure_register, get_pointers, get_selected, set_pointers, site_errors
from app.services.site_sync import queue_sync, user_edit_locks
from app.services.worker import run_dir
from app.web.templating import templates

router = APIRouter(prefix="/projects", include_in_schema=False)

SLUG_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
TRACKED_FIELDS = ("slug", "name", "stack", "env", "base_url")


def get_project_or_404(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def back(message: str, kind: str = "success") -> RedirectResponse:
    return RedirectResponse(f"/projects?{urlencode({'toast': message, 'toast_type': kind})}", status_code=303)


def visible_config(config: dict | None) -> dict:
    return {key: value for key, value in (config or {}).items() if not key.startswith("_")}


def pointer_states(db: Session, project_id: int) -> dict[str, dict]:
    rows = db.execute(
        select(TestCase.code, ProjectTest.status, ProjectTest.notes)
        .join(ProjectTest, ProjectTest.test_case_id == TestCase.id)
        .where(ProjectTest.project_id == project_id, ProjectTest.applicable.is_(True))
    ).all()
    return {code: {"status": status, "note": notes or ""} for code, status, notes in rows}


def testcases_groups(db: Session) -> list[dict]:
    cases = db.scalars(select(TestCase).where(TestCase.is_active.is_(True)).order_by(TestCase.id)).all()
    titles = group_titles(db)
    grouped: dict[str, list[TestCase]] = {}
    for case in cases:
        grouped.setdefault(case.group_code, []).append(case)
    order = {code: index for index, code in enumerate(titles)}
    return [
        {"code": code, "title": titles.get(code, code), "cases": grouped[code]}
        for code in sorted(grouped, key=lambda item: (order.get(item, len(order)), item))
    ]


def validate(
    values: dict[str, str],
    pointers: list[str],
    db: Session,
    current_id: int | None = None,
) -> tuple[dict, list[str], dict[str, str]]:
    errors: dict[str, str] = {}

    slug = values["slug"].strip().lower()
    if not SLUG_PATTERN.match(slug):
        errors["slug"] = "Use 2 to 63 lowercase letters, digits or hyphens."
    else:
        query = select(Project.id).where(Project.slug == slug)
        if current_id is not None:
            query = query.where(Project.id != current_id)
        if db.scalar(query) is not None:
            errors["slug"] = "This slug is already used."

    name = values["name"].strip()
    if not name or len(name) > 150:
        errors["name"] = "Name is required (max 150 characters)."

    if values["stack"] not in STACKS:
        errors["stack"] = "Choose a stack."

    if values["env"] not in ENVS:
        errors["env"] = "Choose an environment."

    base_url = values["base_url"].strip().rstrip("/")
    parsed = urlparse(base_url)
    if parsed.scheme not in ("http", "https") or not parsed.netloc or len(base_url) > 255:
        errors["base_url"] = "Enter a full URL such as https://staging.example.com."

    config: dict = {}
    try:
        config = json.loads(values["config"].strip() or "{}")
        if not isinstance(config, dict):
            raise ValueError
    except ValueError:
        errors["config"] = "Config must be a valid JSON object."

    selected = sorted({code.strip().upper() for code in pointers if code.strip()})
    known = set(db.scalars(select(TestCase.code).where(TestCase.is_active.is_(True))))
    unknown = [code for code in selected if code not in known]
    if unknown:
        errors["pointers"] = f"Unknown pointers: {', '.join(unknown)}."

    cleaned = {
        "slug": slug,
        "name": name,
        "stack": values["stack"],
        "env": values["env"],
        "base_url": base_url,
        "config": config,
    }
    return cleaned, selected, errors


def render_form(
    request: Request,
    db: Session,
    title: str,
    action: str,
    values: dict[str, str],
    selected: list[str],
    errors: dict[str, str],
    readiness: list[str] | None = None,
    sync: dict | None = None,
    states: dict | None = None,
    is_new: bool = False,
    status_code: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "project_form.html",
        {
            "active": "projects",
            "title": title,
            "action": action,
            "values": values,
            "selected": selected,
            "errors": errors,
            "readiness": readiness or [],
            "sync": sync or {},
            "states": states or {},
            "is_new": is_new,
            "groups": testcases_groups(db),
            "stacks": STACKS,
            "envs": ENVS,
        },
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
def list_projects(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    projects = db.scalars(select(Project).order_by(Project.name)).all()
    rows = []
    for project in projects:
        runnable = get_pointers(db, project.id)
        rows.append(
            {
                "project": project,
                "pointers": len(runnable),
                "blocked": len(get_selected(db, project.id)) - len(runnable),
                "sync": (project.config or {}).get("_sync") or {},
                "errors": site_errors(db, project),
            }
        )
    return templates.TemplateResponse(request, "projects.html", {"active": "projects", "rows": rows})


@router.get("/new", response_class=HTMLResponse)
def new_project_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    values = {
        "slug": "",
        "name": "",
        "stack": "laravel",
        "env": "staging",
        "base_url": "",
        "config": json.dumps(config_template(), indent=2),
        "config_origin": "{}",
    }
    return render_form(request, db, "Add project", "/projects/new", values, [], {}, is_new=True)


@router.post("/new", response_class=HTMLResponse)
def create_project(
    request: Request,
    background: BackgroundTasks,
    slug: str = Form(""),
    name: str = Form(""),
    stack: str = Form(""),
    env: str = Form(""),
    base_url: str = Form(""),
    config: str = Form("{}"),
    pointers: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    values = {
        "slug": slug,
        "name": name,
        "stack": stack,
        "env": env,
        "base_url": base_url,
        "config": config,
        "config_origin": "{}",
    }
    cleaned, selected, errors = validate(values, pointers, db)
    if errors:
        return render_form(
            request, db, "Add project", "/projects/new", values, selected, errors, is_new=True, status_code=422
        )
    typed = cleaned["config"]
    locks = user_edit_locks({}, typed) | set(typed.get("locked", []))
    if locks:
        typed["locked"] = sorted(locks)
    project = Project(**cleaned)
    db.add(project)
    db.commit()
    set_pointers(db, project, selected)
    queue_sync(db, project, background, rediscover=True, new=True)
    activity.record(
        request,
        "project.created",
        "project",
        project.id,
        project_id=project.id,
        name=project.name,
        slug=project.slug,
        stack=project.stack,
        env=project.env,
        base_url=project.base_url,
        pointers=len(selected),
    )
    return back(f"{project.name} added. The site scan has started.")


@router.get("/{project_id}/edit", response_class=HTMLResponse)
def edit_project_form(request: Request, project_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    project = get_project_or_404(db, project_id)
    ensure_register(db, project)
    shown = json.dumps(visible_config(project.config), indent=2)
    values = {
        "slug": project.slug,
        "name": project.name,
        "stack": project.stack,
        "env": project.env,
        "base_url": project.base_url,
        "config": shown,
        "config_origin": shown,
    }
    return render_form(
        request,
        db,
        f"Edit {project.name}",
        f"/projects/{project.id}/edit",
        values,
        get_selected(db, project.id),
        {},
        readiness=site_errors(db, project),
        sync=(project.config or {}).get("_sync"),
        states=pointer_states(db, project.id),
    )


@router.post("/{project_id}/edit", response_class=HTMLResponse)
def update_project(
    request: Request,
    background: BackgroundTasks,
    project_id: int,
    slug: str = Form(""),
    name: str = Form(""),
    stack: str = Form(""),
    env: str = Form(""),
    base_url: str = Form(""),
    config: str = Form("{}"),
    config_origin: str = Form(""),
    rescan: str = Form(""),
    pointers: list[str] = Form([]),
    db: Session = Depends(get_db),
):
    project = get_project_or_404(db, project_id)
    values = {
        "slug": slug,
        "name": name,
        "stack": stack,
        "env": env,
        "base_url": base_url,
        "config": config,
        "config_origin": config_origin,
    }
    cleaned, selected, errors = validate(values, pointers, db, current_id=project.id)
    if errors:
        return render_form(
            request,
            db,
            f"Edit {project.name}",
            f"/projects/{project.id}/edit",
            values,
            selected,
            errors,
            sync=(project.config or {}).get("_sync"),
            states=pointer_states(db, project.id),
            status_code=422,
        )
    try:
        origin = json.loads(config_origin) if config_origin.strip() else visible_config(project.config)
        if not isinstance(origin, dict):
            origin = visible_config(project.config)
    except ValueError:
        origin = visible_config(project.config)
    edited = cleaned["config"]
    locks = user_edit_locks(origin, edited) | set(edited.get("locked", []))
    if locks:
        edited["locked"] = sorted(locks)
    else:
        edited.pop("locked", None)
    for key, value in (project.config or {}).items():
        if key.startswith("_"):
            edited.setdefault(key, value)

    before = {field: getattr(project, field) for field in TRACKED_FIELDS}
    before_config = visible_config(project.config)
    before_pointers = set(get_selected(db, project.id))

    base_url_changed = cleaned["base_url"] != project.base_url
    for field, value in cleaned.items():
        setattr(project, field, value)
    db.commit()
    set_pointers(db, project, selected)
    queue_sync(db, project, background, rediscover=bool(rescan) or base_url_changed, reset=base_url_changed)

    detail = activity.changes(before, {field: cleaned[field] for field in TRACKED_FIELDS})
    if visible_config(edited) != before_config:
        detail["config"] = "changed"
    added = sorted(set(selected) - before_pointers)
    removed = sorted(before_pointers - set(selected))
    if added:
        detail["pointers_added"] = ", ".join(added)
    if removed:
        detail["pointers_removed"] = ", ".join(removed)
    if rescan:
        detail["rescan"] = True
    if detail:
        activity.record(
            request, "project.updated", "project", project.id, project_id=project.id, target=project.name, **detail
        )
    return back(f"{project.name} saved.")


@router.post("/{project_id}/toggle")
def toggle_project(request: Request, project_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    project = get_project_or_404(db, project_id)
    project.is_active = not project.is_active
    db.commit()
    activity.record(
        request,
        "project.toggled",
        "project",
        project.id,
        project_id=project.id,
        target=project.name,
        active=bool(project.is_active),
    )
    return back(f"{project.name} {'activated' if project.is_active else 'deactivated'}.")


@router.post("/{project_id}/delete")
def delete_project(request: Request, project_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    project = get_project_or_404(db, project_id)
    name = project.name
    slug = project.slug
    active = db.scalar(
        select(Run.id).where(Run.project_id == project.id, Run.status.in_(("queued", "running"))).limit(1)
    )
    if active is not None:
        return back(f"{name} has a queued or running run. Stop it first.", "error")
    run_ids = list(db.scalars(select(Run.id).where(Run.project_id == project.id)))
    db.delete(project)
    db.commit()
    for run_id in run_ids:
        shutil.rmtree(run_dir(run_id), ignore_errors=True)
    activity.record(
        request, "project.deleted", "project", project_id, target=name, slug=slug, runs_removed=len(run_ids)
    )
    return back(f"{name} deleted.")