from sqlalchemy import Boolean, Enum, ForeignKey, Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base

PRIORITIES = ("P0", "P1", "P2")


class TestGroup(Base):
    """A category of test cases (Login, Cart, ...). Editable at runtime, no deploy needed."""

    __test__ = False
    __tablename__ = "test_groups"

    # Natural key ("LOG"): TestCase.group_code references it directly.
    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    title: Mapped[str] = mapped_column(String(120))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)  # display order in the UI
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)  # hide a group without deleting it

    __table_args__ = (
        Index("ix_test_groups_active_sort", "is_active", "sort_order"),
    )


class TestCase(Base):
    __test__ = False
    __tablename__ = "test_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)  # e.g. "LOG-01"
    # RESTRICT: a group that still has test cases cannot be deleted.
    group_code: Mapped[str] = mapped_column(ForeignKey("test_groups.code", ondelete="RESTRICT"))
    title: Mapped[str] = mapped_column(String(200))
    expected: Mapped[str] = mapped_column(String(255))
    priority: Mapped[str] = mapped_column(Enum(*PRIORITIES, name="test_priority"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    # Use joinedload/selectinload in list queries to avoid N+1 when showing group titles.
    group: Mapped[TestGroup] = relationship(lazy="select")

    __table_args__ = (
        Index("ix_test_cases_group_active", "group_code", "is_active"),
    )