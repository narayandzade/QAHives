from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, DateTime, Enum, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import utcnow

TRIGGERS = ("manual", "schedule", "ci", "deploy")
RUN_STATUSES = ("queued", "running", "passed", "failed", "error", "cancelled")
RESULT_STATUSES = ("passed", "failed", "skipped", "error", "flaky")


class Run(Base):
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    # No index=True here: the composite indexes below already lead with project_id / status.
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    trigger_type: Mapped[str] = mapped_column(Enum(*TRIGGERS, name="run_trigger"), default="manual")
    scope: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(Enum(*RUN_STATUSES, name="run_status"), default="queued")
    queued_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    summary: Mapped[dict | None] = mapped_column(JSON, nullable=True)  # counts, duration, etc.
    log: Mapped[str | None] = mapped_column(Text, nullable=True)  # can be large; avoid selecting in list queries
    remark: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        # Per-project run history, newest first (also covers the project_id FK)
        Index("ix_runs_project_queued", "project_id", "queued_at"),
        # Worker / dashboard: "next queued run", "any running runs", status filters
        Index("ix_runs_status_queued", "status", "queued_at"),
        # Global /runs list ordering
        Index("ix_runs_queued", "queued_at"),
    )


class RunResult(Base):
    __tablename__ = "run_results"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[int] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"))
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="RESTRICT"))
    browser: Mapped[str] = mapped_column(String(16), default="chromium")
    status: Mapped[str] = mapped_column(Enum(*RESULT_STATUSES, name="run_result_status"))
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)

    __table_args__ = (
        # Run detail page and pass/fail counts: WHERE run_id=... [AND status=...]
        Index("ix_run_results_run_status", "run_id", "status"),
        # Test history: WHERE test_case_id=... ORDER BY run_id DESC (also covers the FK)
        Index("ix_run_results_case_run", "test_case_id", "run_id"),
        CheckConstraint("duration_ms >= 0", name="ck_run_results_duration"),
    )