import os
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"
TRUTHY = {"1", "true", "yes", "on"}


@lru_cache(maxsize=1)
def trust_proxy() -> bool:
    value = os.environ.get("TRUST_PROXY")
    if value is None and ENV_FILE.is_file():
        value = dotenv_values(ENV_FILE).get("TRUST_PROXY")
    return (value or "").strip().lower() in TRUTHY


def client_ip(request: Any) -> str | None:
    if request is None:
        return None
    if trust_proxy():
        forwarded = request.headers.get("x-forwarded-for", "")
        last = forwarded.split(",")[-1].strip()
        if last:
            return last
    client = getattr(request, "client", None)
    return client.host if client else None