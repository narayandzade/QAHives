import os

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

DEFAULT_EMAIL_VAR = "QA_USER_EMAIL"
DEFAULT_PASSWORD_VAR = "QA_USER_PASSWORD"


def get_login(login_env: dict | None = None) -> tuple[str, str]:
    login_env = login_env or {}
    email = os.environ.get(login_env.get("email", DEFAULT_EMAIL_VAR)) or os.environ.get(DEFAULT_EMAIL_VAR)
    password = os.environ.get(login_env.get("password", DEFAULT_PASSWORD_VAR)) or os.environ.get(DEFAULT_PASSWORD_VAR)
    if not email or not password:
        raise RuntimeError("Set QA_USER_EMAIL and QA_USER_PASSWORD in .env")
    return email, password
