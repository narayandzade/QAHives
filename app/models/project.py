from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, Enum, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

STACKS = ("laravel", "php", "wordpress", "django", "fastapi", "other")
ENVS = ("staging", "production")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(150))
    stack: Mapped[str] = mapped_column(Enum(*STACKS, name="project_stack"))
    env: Mapped[str] = mapped_column(Enum(*ENVS, name="project_env"), default="staging")
    base_url: Mapped[str] = mapped_column(String(255))
    config: Mapped[dict] = mapped_column(JSON, default=dict)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
