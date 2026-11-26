import secrets
import time
from dataclasses import dataclass

from helpers.project import Project

FIRST_NAME = "Micky"
LAST_NAME = "Mouse Dev"
FULL_NAME = f"{FIRST_NAME} {LAST_NAME}"


@dataclass(frozen=True)
class TestUser:
    __test__ = False

    first_name: str
    last_name: str
    name: str
    email: str
    password: str


def new_user(project: Project) -> TestUser:
    token = f"{int(time.time())}-{secrets.token_hex(3)}"
    return TestUser(
        first_name=FIRST_NAME,
        last_name=LAST_NAME,
        name=FULL_NAME,
        email=f"{project.email_prefix}+{token}@{project.email_domain}",
        password=f"Qa!{secrets.token_urlsafe(9)}",
    )