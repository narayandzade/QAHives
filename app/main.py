from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from app.core.db import Base, SessionLocal, engine
from app.core.seed import seed_test_cases
from app.services.worker import fail_stale_runs, start_worker
from app.web import testcases, projects, runs, settings
from app.web.routes import router as web_router

STATIC_DIR = Path(__file__).parent / "web" / "static"
STATIC_DIR.mkdir(parents=True, exist_ok=True)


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
install(app)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}