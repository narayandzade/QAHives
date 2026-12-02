import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from starlette.responses import Response

from app.core.db import Base, SessionLocal, engine
from app.core.seed import seed_test_cases
from app.services.worker import fail_stale_runs, start_worker
from app.web import testcases, projects, runs, settings, doctor
from app.web.routes import router as web_router

STATIC_DIR = Path(__file__).parent / "web" / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)

URL_PREFIX = "/QAHives"
ATTR_PATTERN = re.compile(r'(href|src|action)="/(?!/|QAHives/)')


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        seed_test_cases(db)
        fail_stale_runs(db)
    stop = start_worker()
    yield
    stop.set()


from app.web.auth import install
app = FastAPI(title="QAHives", version="0.1.0", lifespan=lifespan)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")
app.include_router(web_router)
app.include_router(projects.router)
app.include_router(testcases.router)
app.include_router(runs.router)
app.include_router(settings.router)
app.include_router(doctor.router)
install(app)


@app.middleware("http")
async def prefix_paths(request: Request, call_next):
    response = await call_next(request)

    location = response.headers.get("location")
    if location and location.startswith("/") and not location.startswith(URL_PREFIX + "/"):
        response.headers["location"] = URL_PREFIX + location

    if "text/html" not in response.headers.get("content-type", ""):
        return response

    body = b""
    async for chunk in response.body_iterator:
        body += chunk
    html = ATTR_PATTERN.sub(lambda m: f'{m.group(1)}="{URL_PREFIX}/', body.decode("utf-8"))

    headers = {k: v for k, v in response.headers.items() if k.lower() != "content-length"}
    return Response(
        content=html,
        status_code=response.status_code,
        headers=headers,
        media_type="text/html",
    )


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}