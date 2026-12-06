import math
import time
from typing import cast
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import Table
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.middleware.base import BaseHTTPMiddleware

from app.core.db import Base, get_db
from app.core.network import client_ip
from app.core.security import password_stamp, sign, unsign
from app.core.throttle import FailureThrottle
from app.models.user import User
from app.services import activity
from app.services import auth as svc
from app.web.templating import templates

COOKIE = "qa_session"
SHORT_TTL = 12 * 3600
LONG_TTL = 30 * 86400
OPEN_PREFIXES = ("/static", "/health", "/favicon.ico")
MCP_PATH = "/mcp"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")
NOTICES = {
    "signed_out": "You have been signed out.",
    "expired": "Your session has expired. Please sign in again.",
}

IP_FAIL_LIMIT = 20
IP_FAIL_WINDOW = 15 * 60
login_throttle = FailureThrottle(IP_FAIL_LIMIT, IP_FAIL_WINDOW)

router = APIRouter()


def safe_next(value):
    if not value or not value.startswith("/") or value.startswith("//") or "\\" in value:
        return "/"
    parts = urlsplit(value)
    if parts.scheme or parts.netloc or parts.path.startswith("/login"):
        return "/"
    return value


def is_secure(request):
    return request.url.scheme == "https" or request.headers.get("x-forwarded-proto") == "https"


def is_mcp(path):
    return path == MCP_PATH or path.startswith(MCP_PATH + "/")


def set_session(response, request, user, remember):
    ttl = LONG_TTL if remember else SHORT_TTL
    token = sign({"u": user.id, "e": int(time.time()) + ttl, "v": password_stamp(user.password_hash)})
    response.set_cookie(
        COOKIE,
        token,
        max_age=ttl if remember else None,
        httponly=True,
        samesite="lax",
        secure=is_secure(request),
        path="/",
    )


def identity_from_cookie(token):
    data = unsign(token) if token else None
    if not data or not isinstance(data.get("u"), int):
        return None
    gen = get_db()
    db = next(gen)
    try:
        user = db.get(User, data["u"])
        if user is None or not user.is_active or password_stamp(user.password_hash) != data.get("v"):
            return None
        return svc.identity(user)
    finally:
        gen.close()


def same_origin(request):
    source = request.headers.get("origin") or request.headers.get("referer")
    if not source:
        return True
    allowed = {request.headers.get("host"), request.headers.get("x-forwarded-host")}
    return urlsplit(source).netloc in allowed


def wants_json(request):
    accept = request.headers.get("accept", "")
    return (
        "application/json" in accept
        or bool(request.headers.get("x-requested-with"))
        or request.url.path.endswith("/state")
    )


def deny(request, had_token):
    if wants_json(request):
        response = JSONResponse({"detail": "Authentication required."}, status_code=401)
    else:
        target = "/login"
        if request.method == "GET" and request.url.path != "/":
            full = request.url.path + (f"?{request.url.query}" if request.url.query else "")
            target += f"?next={quote(full, safe='')}"
        if had_token:
            target += ("&" if "?" in target else "?") + "notice=expired"
        response = RedirectResponse(target, status_code=303)
    if had_token:
        response.delete_cookie(COOKIE, path="/")
    return response


class AuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        path = request.url.path
        if path.startswith(OPEN_PREFIXES) or is_mcp(path):
            return await call_next(request)
        if request.method not in SAFE_METHODS and not same_origin(request):
            return JSONResponse({"detail": "Cross-site request blocked."}, status_code=403)
        token = request.cookies.get(COOKIE)
        request.state.user = await run_in_threadpool(identity_from_cookie, token)
        if request.state.user is None and path != "/login":
            return deny(request, bool(token))
        response = await call_next(request)
        response.headers.setdefault("Cache-Control", "no-store")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        return response


def render_login(request, status=200, **context):
    base = {"request": request, "identifier": "", "error": None, "notice": None, "next_url": ""}
    base.update(context)
    return templates.TemplateResponse(request, "login.html", base, status_code=status)


@router.get("/login")
def login_page(request: Request, next: str = "", notice: str = ""):
    if getattr(request.state, "user", None):
        return RedirectResponse(safe_next(next), status_code=303)
    return render_login(request, next_url=safe_next(next) if next else "", notice=NOTICES.get(notice))


@router.post("/login")
def login(
    request: Request,
    identifier: str = Form(""),
    password: str = Form(""),
    remember: str = Form(""),
    next: str = Form(""),
    db: Session = Depends(get_db),
):
    next_url = safe_next(next) if next else ""
    ip = client_ip(request) or "unknown"

    wait = login_throttle.retry_after(ip)
    if wait:
        response = render_login(
            request,
            429,
            identifier=identifier,
            next_url=next_url,
            error=f"Too many attempts. Try again in {math.ceil(wait / 60)} min.",
        )
        response.headers["Retry-After"] = str(wait)
        return response

    if not identifier.strip() or not password:
        return render_login(
            request,
            400,
            identifier=identifier,
            next_url=next_url,
            error="Enter your username or email and your password.",
        )
    user, error = svc.authenticate(db, identifier, password)
    if error or user is None:
        login_throttle.hit(ip)
        activity.record(
            request,
            "auth.login_failed",
            "user",
            actor_name=identifier.strip()[:120] or "unknown",
            reason=error,
        )
        return render_login(request, 401, identifier=identifier, next_url=next_url, error=error)
    activity.record(request, "auth.login", "user", user.id, actor=user)
    response = RedirectResponse(safe_next(next), status_code=303)
    set_session(response, request, user, bool(remember))
    return response


@router.post("/logout")
def logout(request: Request):
    activity.record(request, "auth.logout", "user", getattr(getattr(request.state, "user", None), "id", None))
    response = RedirectResponse("/login?notice=signed_out", status_code=303)
    response.delete_cookie(COOKIE, path="/")
    return response


def prepare():
    gen = get_db()
    db = next(gen)
    try:
        Base.metadata.create_all(
            bind=db.get_bind(),
            tables=[cast(Table, User.__table__)],
        )
        svc.ensure_admin(db)
    finally:
        gen.close()


def install(app):
    from app.web.activity import router as activity_router
    from app.web.users import router as users_router

    prepare()
    app.add_middleware(AuthMiddleware)
    app.include_router(router)
    app.include_router(users_router)
    app.include_router(activity_router)