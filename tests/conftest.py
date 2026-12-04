from dotenv import load_dotenv

load_dotenv()

import os
from dataclasses import dataclass
from pathlib import Path

import pytest

from helpers.project import Project


@dataclass
class Credentials:
    email: str
    password: str
    fallbacks: tuple = ()

    @property
    def candidates(self) -> list:
        ordered = [self.password, *self.fallbacks]
        return list(dict.fromkeys(item for item in ordered if item))


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--tids", action="store", default="", help="Comma-separated test IDs, e.g. REG-01,REG-02")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "tid(id): Testcase ID such as REG-02")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    raw = str(config.getoption("--tids") or "")
    wanted = {value.strip().upper() for value in raw.split(",") if value.strip()}
    if not wanted:
        return
    selected: list[pytest.Item] = []
    deselected: list[pytest.Item] = []
    for item in items:
        marker = item.get_closest_marker("tid")
        if marker and marker.args[0] in wanted:
            selected.append(item)
        else:
            deselected.append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
    items[:] = selected


@pytest.fixture(scope="session")
def project() -> Project:
    path = os.environ.get("QA_PROJECT_JSON")
    if not path:
        pytest.exit("QA_PROJECT_JSON is not set", returncode=2)
    return Project.from_file(Path(path))


@pytest.fixture(scope="session")
def credentials() -> Credentials:
    email = (os.environ.get("QA_USER_EMAIL") or "").strip()
    configured = (os.environ.get("QA_USER_PASSWORD") or "").strip()
    raw = os.environ.get("QA_USER_PASSWORD_FALLBACKS") or "123456,12345678"
    fallbacks = tuple(item.strip() for item in raw.split(",") if item.strip())
    password = configured or (fallbacks[0] if fallbacks else "")
    if not email or not password:
        pytest.skip("QA_USER_EMAIL and a password (QA_USER_PASSWORD or QA_USER_PASSWORD_FALLBACKS) are not set")
    return Credentials(email=email, password=password, fallbacks=fallbacks)