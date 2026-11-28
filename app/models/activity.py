from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import utcnow  # re-exported: services may still `from app.models.activity import utcnow`

# BIGINT on MySQL (an audit log grows without bound), plain INTEGER on SQLite so autoincrement works.
BigId = BigInteger().with_variant(Integer, "sqlite")


class Activity(Base):
    """Append-only audit log. Write-heavy, so keep the index count small."""

    __tablename__ = "activity_log"

    id: Mapped[int] = mapped_column(BigId, primary_key=True, autoincrement=True)
    # SET NULL keeps the log row when a user is deleted; `actor` below is the snapshot.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor: Mapped[str] = mapped_column(String(120), default="system")  # display name at time of action
    action: Mapped[str] = mapped_column(String(48))  # e.g. "run.start", "user.create"
    entity_type: Mapped[str] = mapped_column(String(32))
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Deliberately NOT a FK: history must survive project deletion.
    project_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    detail: Mapped[str | None] = mapped_column(Text, nullable=True)  # JSON/text diff
    ip: Mapped[str | None] = mapped_column(String(45), nullable=True)  # 45 chars fits IPv6
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    __table_args__ = (
        # Test history page: WHERE entity_type=... AND entity_id=... ORDER BY created_at DESC
        Index("ix_activity_entity", "entity_type", "entity_id", "created_at"),
        # Per-user feed, newest first (also covers the user_id FK)
        Index("ix_activity_user", "user_id", "created_at"),
        # Per-project feed, newest first
        Index("ix_activity_project", "project_id", "created_at"),
        # Global feed ordering and retention/cleanup by date
        Index("ix_activity_created", "created_at"),
    )