from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

STATUSES = ("todo", "in_progress", "done", "skipped", "blocked")
RESULTS = ("passed", "failed", "skipped", "error")


class ProjectTest(Base):
    __tablename__ = "project_tests"

    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id"), primary_key=True)
    applicable: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(Enum(*STATUSES, name="project_test_status"), default="todo")
    last_result: Mapped[str | None] = mapped_column(Enum(*RESULTS, name="project_test_result"), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)