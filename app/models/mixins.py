"""Shared building blocks for all models, so every table follows the same conventions."""

from datetime import datetime, timezone

from sqlalchemy import DateTime
from sqlalchemy.orm import Mapped, mapped_column


def utcnow() -> datetime:
    """Naive UTC 'now'. All timestamps in the app are stored as UTC.

    Used instead of server_default=func.now(), which depends on the DB server's
    timezone and silently mixes time zones across environments.
    """
    return datetime.now(timezone.utc).replace(tzinfo=None)


class CreatedAtMixin:
    """Adds a non-null UTC `created_at` column."""

    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, nullable=False)