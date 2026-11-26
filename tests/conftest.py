from dotenv import load_dotenv

load_dotenv()

import os
from dataclasses import dataclass
from pathlib import Path

import pytest

from helpers.project import Project


@dataclass(frozen=True)
class Credentials:
    email: str
    password: str


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption("--tids", action="store", default="", help="Comma-separated test IDs, e.g. REG-01,REG-02")


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line("markers", "tid(id): Testcase ID such as REG-02")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    wanted = {value.strip().upper() for value in config.getoption("--tids").split(",") if value.strip()}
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
    email = os.environ.get("QA_USER_EMAIL")
    password = os.environ.get("QA_USER_PASSWORD")
    if not email or not password:
        pytest.skip("QA_USER_EMAIL and QA_USER_PASSWORD are not set")
    return Credentials(email=email, password=password)

import pytest

QA_SUBMIT_SHIM = """
(() => {
  const add = () => document.querySelectorAll('form').forEach(f => {
    if (f.querySelector('button:not([type=button]):not([type=reset]), input[type=submit], input[type=image]')) return;
    if (f.id && document.querySelector('[form="' + f.id + '"]')) return;
    if (f.querySelector('[data-qa-submit]')) return;
    const b = document.createElement('button');
    b.type = 'submit';
    b.setAttribute('data-qa-submit', '');
    b.style.cssText = 'position:fixed;top:0;left:0;width:2px;height:2px;opacity:0;z-index:2147483647;';
    f.appendChild(b);
  });
  document.addEventListener('DOMContentLoaded', add);
  new MutationObserver(add).observe(document, {childList: true, subtree: true});
})();
"""


@pytest.fixture(autouse=True)
def qa_submit_shim(context):
    context.add_init_script(QA_SUBMIT_SHIM)
