from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Enum, Index, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.models.mixins import CreatedAtMixin

STACKS = ("laravel", "php", "wordpress", "django", "fastapi", "other")
ENVS = ("staging", "production")


class Project(CreatedAtMixin, Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)  # unique constraint creates the lookup index
    name: Mapped[str] = mapped_column(String(150))
    stack: Mapped[str] = mapped_column(Enum(*STACKS, name="project_stack"))
    env: Mapped[str] = mapped_column(Enum(*ENVS, name="project_env"), default="staging")
    base_url: Mapped[str] = mapped_column(String(255))
    # Site config + discovered pointers. Never filter on keys inside it; promote to a column if you need to.
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)

    __table_args__ = (
        # Projects list: active first, newest first
        Index("ix_projects_active_created", "is_active", "created_at"),
    )