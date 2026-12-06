import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import redis
from dotenv import dotenv_values
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text
from starlette.responses import Response

from app.core.db import Base, SessionLocal, engine
from app.core.seed import seed_test_cases
from app.services.worker import fail_stale_runs, start_worker
from app.web import testcases, projects, runs, settings, doctor
from app.web.auth import install
from app.web.routes import router as web_router
from app.mcp_server.http import mcp_app, session_manager


ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = Path(__file__).parent / "web" / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Rate limiting (local Redis): 100 requests per 1 minute per client IP
# ---------------------------------------------------------------------------
RATE_LIMIT = 100          # max requests
RATE_WINDOW_SECONDS = 60  # per 1 minute
RATE_LIMIT_EXEMPT_PATHS = {"/health"}

r = redis.Redis(
    host="localhost",
    port=6379,
    db=0,
    decode_responses=True,
    socket_connect_timeout=1,  # don't hang requests if Redis is down
    socket_timeout=1,
)


def rate_limiter(request: Request) -> None:
    if request.url.path in RATE_LIMIT_EXEMPT_PATHS:
        return

    client_ip = request.client.host if request.client else "unknown"
    key = f"rate_limit:{client_ip}"

    try:
        pipe = r.pipeline()
        pipe.incr(key)
        pipe.ttl(key)
        count, ttl = pipe.execute()

        # Set expiry on first hit, and repair a key that somehow has no TTL
        if count == 1 or ttl < 0:
            r.expire(key, RATE_WINDOW_SECONDS)
            ttl = RATE_WINDOW_SECONDS
    except redis.RedisError:
        # Fail open: if Redis is unavailable, don't take the whole app down
        return

    if count > RATE_LIMIT:
        raise HTTPException(
            status_code=429,
            detail="Too Many Requests",
            headers={"Retry-After": str(max(ttl, 1))},
        )


# ---------------------------------------------------------------------------
# URL prefix
# ---------------------------------------------------------------------------
def read_prefix() -> str:
    value = (dotenv_values(ROOT / ".env").get("URL_PREFIX") or "").strip().strip("/")
    return f"/{value}" if value else ""


URL_PREFIX = read_prefix()


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    async with session_manager.run():
        Base.metadata.create_all(bind=engine)
        with SessionLocal() as db:
            seed_test_cases(db)
            fail_stale_runs(db)
        stop = start_worker()
        yield
        stop.set()


def install_prefix(app: FastAPI, prefix: str) -> None:
    pattern = re.compile(r'(href|src|action)="/(?!/|' + re.escape(prefix.lstrip("/")) + r'/)')

    @app.middleware("http")
    async def prefix_paths(request: Request, call_next):
        response = await call_next(request)

        location = response.headers.get("location")
        if location and location.startswith("/") and not location.startswith(prefix + "/"):
            response.headers["location"] = prefix + location

        if "text/html" not in response.headers.get("content-type", ""):
            return response

        body = b""
        async for chunk in response.body_iterator:
            body += chunk
        html = pattern.sub(lambda m: f'{m.group(1)}="{prefix}/', body.decode("utf-8"))

        headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
        return Response(
            content=html,
            status_code=response.status_code,
            headers=headers,
            media_type="text/html",
        )


# The dependency is applied globally to every route (static files are mounted
# separately, so they are not rate limited).
app = FastAPI(
    title="QAHives",
    version="0.1.0",
    lifespan=lifespan,
    dependencies=[Depends(rate_limiter)],
)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(web_router)
app.include_router(projects.router)
app.include_router(testcases.router)
app.include_router(runs.router)
app.include_router(settings.router)
app.include_router(doctor.router)
app.mount("/mcp", mcp_app)
install(app)

if URL_PREFIX:
    install_prefix(app, URL_PREFIX)


@app.get("/health")
def health():
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
        return {"status": "ok"}
    except Exception:
        raise HTTPException(status_code=503, detail="Database unavailable")