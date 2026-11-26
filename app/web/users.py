from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.user import User
from app.services import activity
from app.services import auth as svc
from app.web.templating import templates

router = APIRouter(prefix="/users")

NOTICES = {
    "created": "User created.",
    "updated": "User updated.",
    "deleted": "User deleted.",
    "enabled": "User activated.",
    "disabled": "User deactivated.",
}
ERRORS = {
    "self": "You can't do that to your own account.",
    "last_admin": "At least one active administrator is required.",
    "missing": "That user no longer exists.",
}


def admin_only(request: Request):
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required.")
    return user


def back(**params):
    query = urlencode(params)
    return RedirectResponse(f"/users?{query}" if query else "/users", status_code=303)


def render_form(request, me, target, values, errors, status=200):
    account: Any = target
    context = {
        "request": request,
        "me": me,
        "target": target,
        "values": values,
        "errors": errors,
        "self_edit": bool(account is not None and account.id == me.id),
    }
    return templates.TemplateResponse(request, "user_form.html", context, status_code=status)


@router.get("")
def list_users(
    request: Request,
    q: str = "",
    role: str = "",
    notice: str = "",
    error: str = "",
    me=Depends(admin_only),
    db: Session = Depends(get_db),
):
    query = db.query(User)
    term = q.strip().lower()
    if term:
        like = f"%{term}%"
        query = query.filter(
            or_(
                func.lower(User.username).like(like),
                func.lower(User.email).like(like),
                func.lower(User.full_name).like(like),
            )
        )
    if role in svc.ROLES:
        query = query.filter(User.role == role)
    users = [svc.row(u, me.id) for u in query.order_by(User.created_at.desc(), User.id.desc()).all()]
    stats = {
        "total": db.query(func.count(User.id)).scalar() or 0,
        "active": db.query(func.count(User.id)).filter(User.is_active.is_(True)).scalar() or 0,
        "admins": db.query(func.count(User.id)).filter(User.role == "admin").scalar() or 0,
    }
    stats["inactive"] = stats["total"] - stats["active"]
    context = {
        "request": request,
        "me": me,
        "users": users,
        "stats": stats,
        "q": q,
        "role": role if role in svc.ROLES else "",
        "notice": NOTICES.get(notice),
        "error": ERRORS.get(error),
    }
    return templates.TemplateResponse(request, "users.html", context)


@router.get("/new")
def new_user_form(request: Request, me=Depends(admin_only)):
    values = {"full_name": "", "username": "", "email": "", "role": "user", "is_active": True}
    return render_form(request, me, None, values, {})


@router.post("/new")
def create_user(
    request: Request,
    full_name: str = Form(""),
    username: str = Form(""),
    email: str = Form(""),
    role: str = Form("user"),
    is_active: str = Form(""),
    password: str = Form(""),
    confirm: str = Form(""),
    me=Depends(admin_only),
    db: Session = Depends(get_db),
):
    values = svc.clean(
        {"full_name": full_name, "username": username, "email": email, "role": role, "is_active": is_active}
    )
    errors = svc.validate(db, values, password, confirm, require_password=True)
    if errors:
        return render_form(request, me, None, values, errors, 400)
    user = svc.create_user(db, values, password)
    activity.record(
        request,
        "user.created",
        "user",
        user.id,
        target=values["username"],
        email=values["email"],
        role=values["role"],
        active=values["is_active"],
    )
    return back(notice="created")


@router.get("/{user_id}/edit")
def edit_user_form(user_id: int, request: Request, me=Depends(admin_only), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        return back(error="missing")
    account: Any = target
    values = {
        "full_name": account.full_name,
        "username": account.username,
        "email": account.email,
        "role": account.role,
        "is_active": bool(account.is_active),
    }
    return render_form(request, me, target, values, {})


@router.post("/{user_id}/edit")
def update_user(
    user_id: int,
    request: Request,
    full_name: str = Form(""),
    username: str = Form(""),
    email: str = Form(""),
    role: str = Form("user"),
    is_active: str = Form(""),
    password: str = Form(""),
    confirm: str = Form(""),
    me=Depends(admin_only),
    db: Session = Depends(get_db),
):
    target = db.get(User, user_id)
    if target is None:
        return back(error="missing")
    account: Any = target
    values = svc.clean(
        {"full_name": full_name, "username": username, "email": email, "role": role, "is_active": is_active}
    )
    if account.id == me.id:
        values["role"] = account.role
        values["is_active"] = bool(account.is_active)
    errors = svc.validate(db, values, password, confirm, target=target)
    currently_active_admin = account.role == "admin" and bool(account.is_active)
    losing_admin = currently_active_admin and (values["role"] != "admin" or not values["is_active"])
    if losing_admin and svc.active_admins(db) <= 1:
        errors["role"] = "At least one active administrator is required."
    if errors:
        return render_form(request, me, target, values, errors, 400)
    before = {
        "full_name": account.full_name,
        "username": account.username,
        "email": account.email,
        "role": account.role,
        "is_active": bool(account.is_active),
    }
    svc.update_user(db, target, values, password)
    detail = activity.changes(before, values)
    if password:
        detail["password"] = "changed"
    if detail:
        activity.record(request, "user.updated", "user", user_id, target=values["username"], **detail)
    return back(notice="updated")


@router.post("/{user_id}/toggle")
def toggle_user(user_id: int, request: Request, me=Depends(admin_only), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        return back(error="missing")
    account: Any = target
    if account.id == me.id:
        return back(error="self")
    if svc.would_remove_last_admin(db, target):
        return back(error="last_admin")
    new_state = not bool(account.is_active)
    svc.set_active(db, target, new_state)
    activity.record(request, "user.toggled", "user", user_id, target=account.username, active=new_state)
    return back(notice="enabled" if new_state else "disabled")


@router.post("/{user_id}/delete")
def delete_user(user_id: int, request: Request, me=Depends(admin_only), db: Session = Depends(get_db)):
    target = db.get(User, user_id)
    if target is None:
        return back(error="missing")
    account: Any = target
    if account.id == me.id:
        return back(error="self")
    if svc.would_remove_last_admin(db, target):
        return back(error="last_admin")
    username, email, role = account.username, account.email, account.role
    db.delete(target)
    db.commit()
    activity.record(request, "user.deleted", "user", user_id, target=username, email=email, role=role)
    return back(notice="deleted")