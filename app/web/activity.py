from urllib.parse import urlencode

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.test_case import TestCase
from app.models.user import User
from app.services import activity as svc
from app.web.templating import templates

router = APIRouter()


def current(request: Request):
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    return user


@router.get("/activity")
def activity_page(
    request: Request,
    user_id: int = 0,
    action: str = "",
    project_id: int = 0,
    page: int = 1,
    me=Depends(current),
    db: Session = Depends(get_db),
):
    if not me.is_admin:
        user_id = me.id
    if action not in svc.LABELS:
        action = ""
    rows, total, page, pages = svc.page(db, user_id, action, project_id, page)
    people = []
    if me.is_admin:
        people = [
            {"id": uid, "name": full_name or username}
            for uid, full_name, username in db.query(User.id, User.full_name, User.username).order_by(User.username)
        ]
    projects = sorted(svc.project_names(db).items(), key=lambda pair: pair[1].lower())
    filters = {"user_id": user_id or "", "action": action, "project_id": project_id or ""}
    context = {
        "request": request,
        "me": me,
        "active": "activity",
        "rows": rows,
        "total": total,
        "page": page,
        "pages": pages,
        "people": people,
        "projects": projects,
        "actions": svc.LABELS,
        "filters": filters,
        "qs": urlencode({key: value for key, value in filters.items() if value}),
    }
    return templates.TemplateResponse(request, "activity.html", context)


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