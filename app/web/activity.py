from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.test_case import TestCase
from app.models.user import User
from app.services import activity as svc
from app.web.templating import templates

router = APIRouter()

PER_PAGE_OPTIONS = [10, 25, 50, 100]
DEFAULT_PER_PAGE = 25
PURGE_DAYS = [7, 30, 90, 180, 365]
DEFAULT_PURGE_DAYS = 90


def current(request: Request):
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


def require_admin(me=Depends(current)):
    if not me.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return me


def to_int(value: object, default: int = 0) -> int:
    try:
        return max(int(str(value)), 0)
    except (TypeError, ValueError):
        return default


@router.get("/activity")
def activity_page(
    request: Request,
    user_id: str = "",
    action: str = "",
    project_id: str = "",
    page: str = "1",
    per_page: str = "",
    purged: str = "",
    me=Depends(current),
    db: Session = Depends(get_db),
):
    user_filter = to_int(user_id)
    project_filter = to_int(project_id)
    page_no = max(to_int(page, 1), 1)
    per_page_no = to_int(per_page, DEFAULT_PER_PAGE)
    if per_page_no not in PER_PAGE_OPTIONS:
        per_page_no = DEFAULT_PER_PAGE
    if not me.is_admin:
        user_filter = me.id
    action_filter = action if action in svc.LABELS else ""
    rows, total, page_no, pages = svc.page(db, user_filter, action_filter, project_filter, page_no, per_page_no)
    people = []
    if me.is_admin:
        people = [
            {"id": uid, "name": full_name or username}
            for uid, full_name, username in db.query(User.id, User.full_name, User.username).order_by(User.username)
        ]
    projects = sorted(svc.project_names(db).items(), key=lambda pair: pair[1].lower())
    filters = {"user_id": user_filter or "", "action": action_filter, "project_id": project_filter or ""}
    context = {
        "request": request,
        "me": me,
        "active": "activity",
        "rows": rows,
        "total": total,
        "page": page_no,
        "pages": pages,
        "per_page": per_page_no,
        "per_page_options": PER_PAGE_OPTIONS,
        "people": people,
        "projects": projects,
        "actions": svc.LABELS,
        "filters": filters,
        "qs": urlencode({key: value for key, value in filters.items() if value}),
        "purge_days": PURGE_DAYS,
        "default_purge_days": DEFAULT_PURGE_DAYS,
        "purged": to_int(purged) if me.is_admin and purged != "" else None,
    }
    return templates.TemplateResponse(request, "activity.html", context)


@router.post("/activity/purge")
def purge_activity(
    request: Request,
    days: str = Form(""),
    me=Depends(require_admin),
    db: Session = Depends(get_db),
):
    if days == "all":
        keep_days = None
    else:
        keep_days = to_int(days)
        if keep_days not in PURGE_DAYS:
            raise HTTPException(status_code=400, detail="Choose a valid retention period.")
    removed = svc.purge(db, keep_days)
    svc.record(
        request,
        "activity.purged",
        "activity",
        older_than="everything" if keep_days is None else f"{keep_days} days",
        deleted=removed,
    )
    return RedirectResponse(f"/activity?purged={removed}", status_code=303)


@router.get("/activity/tests/{case_id}")
def test_history_page(case_id: int, request: Request, me=Depends(current), db: Session = Depends(get_db)):
    case = db.get(TestCase, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Test case not found.")
    history, summary = svc.test_history(db, case_id)
    context = {
        "request": request,
        "me": me,
        "active": "testcases",
        "case": case,
        "history": history,
        "summary": summary,
    }
    return templates.TemplateResponse(request, "test_history.html", context)