import json
import logging
import os
import shutil
import signal
import subprocess
import threading
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.db import SessionLocal
from app.models import Project, ProjectTest, Run, RunResult, TestCase
from app.services import activity
from app.services import settings as settings_service
from app.services.runner import ROOT, credentials_env, pytest_command
from app.services.site_config import SiteInvalidError, run_payload

RUNS_ROOT = ROOT / "artifacts" / "runs"
POLL_SECONDS = 2
RUN_TIMEOUT_SECONDS = 1800
OUTCOME_ORDER = ["error", "failed", "passed", "skipped"]
SUMMARY_KEYS = ("total", "passed", "failed", "error", "skipped", "p0_failed")

logger = logging.getLogger("mastermind.worker")

_lock = threading.Lock()
_processes: dict[int, subprocess.Popen] = {}
_cancelled: set[int] = set()


def run_dir(run_id: int) -> Path:
    return RUNS_ROOT / str(run_id)


def kill_tree(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        try:
            process.kill()
        except Exception:
            pass


def request_stop(run_id: int) -> None:
    with _lock:
        _cancelled.add(run_id)
        process = _processes.get(run_id)
    if process is not None and process.poll() is None:
        kill_tree(process)


def was_cancelled(run_id: int) -> bool:
    with _lock:
        return run_id in _cancelled


def forget(run_id: int) -> None:
    with _lock:
        _cancelled.discard(run_id)
        _processes.pop(run_id, None)


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            records.append(json.loads(line))
        except ValueError:
            continue
    return records


def read_results(directory: Path) -> list[dict]:
    return read_jsonl(directory / "results.jsonl")


def current_test(directory: Path) -> dict | None:
    events = read_jsonl(directory / "events.jsonl")
    if events and events[-1].get("type") == "start" and events[-1].get("tid"):
        return events[-1]
    return None


def claim_next(db: Session) -> Run | None:
    run_id = db.scalar(select(Run.id).where(Run.status == "queued").order_by(Run.queued_at, Run.id).limit(1))
    if run_id is None:
        return None
    claimed = db.execute(
        update(Run).where(Run.id == run_id, Run.status == "queued").values(status="running", started_at=datetime.now())
    )
    db.commit()
    if claimed.rowcount != 1:
        return None
    return db.get(Run, run_id)


def log_finish(run_id, project_id, started, finished, status, summary, log) -> None:
    summary = summary or {}
    detail = {key: summary[key] for key in SUMMARY_KEYS if key in summary}
    detail["status"] = status
    if started and finished:
        detail["duration_s"] = round((finished - started).total_seconds())
    if status == "error":
        errors = summary.get("errors")
        text = (log or "").strip()
        if errors:
            detail["reason"] = activity.clip(errors[0])
        elif text and len(text) <= 300:
            detail["reason"] = activity.clip(text.splitlines()[0])
        elif "exit_code" in summary:
            detail["reason"] = f"exit code {summary['exit_code']}"
    action = "run.failed" if status == "error" else "run.finished"
    activity.record(None, action, "run", run_id, project_id=project_id, actor_name="system", **detail)


def finish(db: Session, run: Run, status: str, summary: dict, log: str | None = None) -> None:
    run_id, project_id, started = run.id, run.project_id, run.started_at
    finished = datetime.now()
    run.status = status
    run.finished_at = finished
    run.summary = summary
    run.log = log
    db.commit()
    log_finish(run_id, project_id, started, finished, status, summary, log)


def fail_stale_runs(db: Session) -> None:
    stale = db.execute(select(Run.id, Run.project_id).where(Run.status == "running")).all()
    if not stale:
        return
    db.execute(
        update(Run)
        .where(Run.id.in_([run_id for run_id, _ in stale]), Run.status == "running")
        .values(status="error", finished_at=datetime.now(), log="Interrupted by a restart")
    )
    db.commit()
    for run_id, project_id in stale:
        activity.record(
            None,
            "run.failed",
            "run",
            run_id,
            project_id=project_id,
            actor_name="system",
            status="error",
            reason="Interrupted by a restart",
        )


def reset_run(db: Session, run: Run, directory: Path) -> None:
    if directory.exists():
        shutil.rmtree(directory, ignore_errors=True)
    directory.mkdir(parents=True, exist_ok=True)
    db.execute(delete(RunResult).where(RunResult.run_id == run.id))
    run.summary = None
    run.log = None
    run.finished_at = None
    db.commit()


def ingest(db: Session, run: Run, project: Project, results: list[dict]) -> None:
    case_ids = dict(db.execute(select(TestCase.code, TestCase.id)).all())
    worst: dict[int, str] = {}
    rows = []
    for item in results:
        case_id = case_ids.get(item["tid"])
        if case_id is None:
            continue
        rows.append(
            RunResult(
                run_id=run.id,
                test_case_id=case_id,
                browser=item.get("browser", "chromium"),
                status=item["outcome"],
                duration_ms=item.get("duration_ms", 0),
                error_message=item.get("error"),
            )
        )
        previous = worst.get(case_id, item["outcome"])
        worst[case_id] = min(previous, item["outcome"], key=OUTCOME_ORDER.index)
    db.add_all(rows)
    now = datetime.now()
    for case_id, outcome in worst.items():
        register = db.get(ProjectTest, (project.id, case_id))
        if register is not None:
            register.last_result = outcome
            register.last_run_at = now
    db.commit()


def execute_run(run_id: int) -> None:
    with SessionLocal() as db:
        run = db.get(Run, run_id)
        project = db.get(Project, run.project_id)
        directory = run_dir(run.id)
        reset_run(db, run, directory)

        if was_cancelled(run.id):
            finish(db, run, "cancelled", {"stopped": True}, "Stopped by user")
            return

        requested = list((run.scope or {}).get("pointers") or [])
        try:
            payload = run_payload(db, project, requested or None)
        except SiteInvalidError as error:
            finish(db, run, "error", {"errors": error.errors}, "\n".join(error.errors))
            return

        run.summary = {"total": len(payload["pointers"])}
        db.commit()

        common = settings_service.common_env(db)

        project_file = directory / "project.json"
        project_file.write_text(json.dumps(payload))

        python_path = os.pathsep.join(filter(None, [str(ROOT / "tests"), os.environ.get("PYTHONPATH")]))
        env = {
            **os.environ,
            "QA_PROJECT_JSON": str(project_file),
            "QA_RUN_DIR": str(directory),
            "PYTHONPATH": python_path,
            **credentials_env(payload, common),
        }
        command = pytest_command(payload["pointers"], directory / "output", reporter=True)
        log_path = directory / "pytest.log"

        with log_path.open("w", encoding="utf-8") as log_file:
            process = subprocess.Popen(
                command,
                cwd=ROOT,
                env=env,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            with _lock:
                _processes[run.id] = process
                stop_now = run.id in _cancelled
            if stop_now:
                kill_tree(process)
            try:
                code = process.wait(timeout=RUN_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                kill_tree(process)
                process.wait()
                code = -9

        results = read_results(directory)
        ingest(db, run, project, results)

        priorities = dict(db.execute(select(TestCase.code, TestCase.priority)).all())
        counts = {name: sum(1 for item in results if item["outcome"] == name) for name in OUTCOME_ORDER}
        p0_failed = sum(
            1 for item in results if item["outcome"] in ("failed", "error") and priorities.get(item["tid"]) == "P0"
        )
        stopped = was_cancelled(run.id)
        summary = {
            "total": len(payload["pointers"]) if stopped else len(results),
            **counts,
            "p0_failed": p0_failed,
            "exit_code": code,
        }
        if stopped:
            summary["stopped"] = True

        if stopped:
            status = "cancelled"
        elif not results or code not in (0, 1):
            status = "error"
        elif p0_failed:
            status = "failed"
        else:
            status = "passed"

        log_tail = log_path.read_text(encoding="utf-8", errors="replace")[-6000:] if log_path.exists() else None
        finish(db, run, status, summary, log_tail)


def mark_error(run_id: int, message: str) -> None:
    with SessionLocal() as db:
        run = db.get(Run, run_id)
        if run is not None and run.status == "running":
            finish(db, run, "error", run.summary or {}, message)


def run_loop(stop: threading.Event) -> None:
    while not stop.is_set():
        run_id = None
        try:
            with SessionLocal() as db:
                run = claim_next(db)
                run_id = run.id if run else None
            if run_id is None:
                stop.wait(POLL_SECONDS)
                continue
            execute_run(run_id)
        except Exception as error:
            logger.exception("worker error")
            if run_id is not None:
                mark_error(run_id, str(error))
            stop.wait(POLL_SECONDS)
        finally:
            if run_id is not None:
                forget(run_id)


def start_worker() -> threading.Event:
    stop = threading.Event()
    threading.Thread(target=run_loop, args=(stop,), name="mastermind-worker", daemon=True).start()
    return stop


if __name__ == "__main__":
    run_loop(threading.Event())