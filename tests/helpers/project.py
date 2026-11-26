import json
from dataclasses import dataclass
from pathlib import Path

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

    @classmethod
    def from_file(cls, path: Path) -> "Project":
        data = json.loads(path.read_text())
        test_user = data.get("test_user", {})
        return cls(
            slug=data["slug"],
            base_url=data["base_url"].rstrip("/"),
            features=frozenset(data.get("features", [])),
            paths=data.get("paths", {}),
            selectors=data.get("selectors", {}),
            ignore_console=tuple(data.get("ignore_console", [])),
            email_prefix=test_user.get("email_prefix", "qa"),
            email_domain=test_user.get("email_domain", "example.com"),
        )

    def url(self, name: str) -> str:
        return f"{self.base_url}{self.paths[name]}"

    def sel(self, name: str) -> str:
        return self.selectors[name]

    def require(self, feature: str) -> None:
        if feature not in self.features:
            pytest.skip(f"feature '{feature}' is not enabled for {self.slug}")

    def is_ignored_console(self, text: str) -> bool:
        return any(pattern in text for pattern in self.ignore_console)