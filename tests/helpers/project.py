import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import pytest


@dataclass(frozen=True)
class Project:
    slug: str
    base_url: str
    features: frozenset[str]
    paths: dict[str, str]
    selectors: dict[str, str]
    ignore_console: tuple[str, ...] = ()
    email_prefix: str = "qa"
    email_domain: str = "example.com"
    name: str = ""
    mail: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_file(cls, path: Path) -> "Project":
        data = json.loads(path.read_text(encoding="utf-8"))
        test_user = data.get("test_user") or {}
        mail = data.get("mail") or {}
        return cls(
            slug=data["slug"],
            base_url=data["base_url"].rstrip("/"),
            features=frozenset(data.get("features") or []),
            paths=data.get("paths") or {},
            selectors=data.get("selectors") or {},
            ignore_console=tuple(data.get("ignore_console") or []),
            email_prefix=test_user.get("email_prefix", "qa"),
            email_domain=test_user.get("email_domain", "example.com"),
            name=str(data.get("name") or ""),
            mail=mail if isinstance(mail, dict) else {},
        )

    @property
    def host(self) -> str:
        return urlparse(self.base_url).netloc.lower()

    @property
    def brand(self) -> str:
        return str(self.mail.get("brand") or self.name or self.slug)

    def url(self, name: str) -> str:
        if name not in self.paths:
            raise KeyError(f"path '{name}' is not configured for {self.slug}")
        value = self.paths[name]
        if value.startswith(("http://", "https://")):
            return value
        if not value.startswith("/"):
            value = "/" + value
        return f"{self.base_url}{value}"

    def sel(self, name: str) -> str:
        if name not in self.selectors:
            raise KeyError(f"selector '{name}' is not configured for {self.slug}")
        return self.selectors[name]

    def require(self, feature: str) -> None:
        if feature not in self.features:
            pytest.skip(f"feature '{feature}' is not enabled for {self.slug}")

    def is_ignored_console(self, text: str) -> bool:
        return any(pattern in text for pattern in self.ignore_console)