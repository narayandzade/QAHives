from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime
from typing import Any, Iterator

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models.project import Project
from app.models.run import Run, RunResult
from app.models.test_case import TestCase

MAX_LIMIT = 100


@contextmanager
def session() -> Iterator[Session]:
    gen = get_db()
    db = next(gen)
    try:
        yield db
    finally:
        gen.close()


def iso(value: Any) -> str | None:
    return value.isoformat() if isinstance(value, datetime) else None


def limit_of(value: int) -> int:
    return max(1, min(int(value), MAX_LIMIT))


def project_row(p: Project) -> dict[str, Any]:
    return {
        "id": p.id,
        "slug": p.slug,
        "name": p.name,
        "stack": p.stack,
        "env": p.env,
        "base_url": p.base_url,
        "is_active": p.is_active,
    }


def run_row(r: Run) -> dict[str, Any]:
    return {
        "id": r.id,
        "project_id": r.project_id,
        "trigger_type": r.trigger_type,
        "scope": r.scope,
        "status": r.status,
        "queued_at": iso(r.queued_at),
        "started_at": iso(r.started_at),
        "finished_at": iso(r.finished_at),
        "summary": r.summary,
        "remark": r.remark,
    }


def result_row(x: RunResult) -> dict[str, Any]:
    return {
        "test_case_id": x.test_case_id,
        "browser": x.browser,
        "status": x.status,
        "duration_ms": x.duration_ms,
        "error_message": x.error_message,
    }


def case_row(c: TestCase) -> dict[str, Any]:
    return {
        "id": c.id,
        "code": c.code,
        "group_code": c.group_code,
        "title": c.title,
        "expected": c.expected,
        "priority": c.priority,
        "is_active": c.is_active,
    }


def list_projects(active_only: bool = False) -> list[dict[str, Any]]:
    with session() as db:
        stmt = select(Project).order_by(Project.id)
        if active_only:
            stmt = stmt.where(Project.is_active.is_(True))
        return [project_row(p) for p in db.scalars(stmt)]


def list_runs(project_id: int | None = None, limit: int = 20) -> list[dict[str, Any]]:
    with session() as db:
        stmt = select(Run).order_by(Run.id.desc()).limit(limit_of(limit))
        if project_id is not None:
            stmt = stmt.where(Run.project_id == project_id)
        return [run_row(r) for r in db.scalars(stmt)]


def get_run(run_id: int) -> dict[str, Any]:
    with session() as db:
        run = db.get(Run, run_id)
        if run is None:
            return {"error": f"Run {run_id} not found"}
        results = db.scalars(
            select(RunResult).where(RunResult.run_id == run_id).order_by(RunResult.id)
        )
        data = run_row(run)
        data["results"] = [result_row(x) for x in results]
        return data


def list_testcases(group_code: str | None = None, active_only: bool = True) -> list[dict[str, Any]]:
    with session() as db:
        stmt = select(TestCase).order_by(TestCase.code)
        if group_code:
            stmt = stmt.where(TestCase.group_code == group_code)
        if active_only:
            stmt = stmt.where(TestCase.is_active.is_(True))
        return [case_row(c) for c in db.scalars(stmt)]