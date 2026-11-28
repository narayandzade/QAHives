from datetime import datetime

from sqlalchemy import Boolean, DateTime, Enum, ForeignKey, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

STATUSES = ("todo", "in_progress", "done", "skipped", "blocked")
RESULTS = ("passed", "failed", "skipped", "error")


class ProjectTest(Base):
    """Association of a project with a test case (composite primary key)."""

    __tablename__ = "project_tests"

    # Deleting a project removes its rows.
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    # RESTRICT: a test case that is still attached to a project cannot be deleted
    # (matches the delete_blocker check in the service layer).
    test_case_id: Mapped[int] = mapped_column(ForeignKey("test_cases.id", ondelete="RESTRICT"), primary_key=True)
    applicable: Mapped[bool] = mapped_column(Boolean, default=False)
    status: Mapped[str] = mapped_column(Enum(*STATUSES, name="project_test_status"), default="todo")
    last_result: Mapped[str | None] = mapped_column(Enum(*RESULTS, name="project_test_result"), nullable=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    notes: Mapped[str | None] = mapped_column(String(255), nullable=True)

    __table_args__ = (
        # PK already covers lookups by project_id; this covers the reverse (test case -> projects),
        # used by delete checks and the test history page.
        Index("ix_project_tests_case", "test_case_id"),
        # "Which tests are applicable for this project" (runnable-codes computation)
        Index("ix_project_tests_project_applicable", "project_id", "applicable"),
    )