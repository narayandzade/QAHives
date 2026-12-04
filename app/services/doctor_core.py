import hashlib
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from dotenv import dotenv_values

ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = ROOT / ".env"
DATA_DIR = Path.home() / "qahives_doctor"
REPORTS_DIR = DATA_DIR / "reports"
BACKUPS_DIR = DATA_DIR / "backups"

Transform = Callable[[str], str]
Edit = tuple[str, Transform]

LEVELS = {"error": 0, "warn": 1, "info": 2, "ok": 3}
REPORT_ID = re.compile(r"^\d{8}-\d{6}$")
LOCAL_HOST = re.compile(r"(localhost|127\.0\.0\.1|\.test$|\.local$)", re.I)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def finding(level, code, title, detail="", fix="", edits: list[Edit] | None = None, key="", area="", file=""):
    items = edits or []
    return {
        "id": digest(f"{code}|{title}|{key or detail}".encode())[:10],
        "level": level,
        "code": code,
        "title": title,
        "detail": detail,
        "fix": fix,
        "edits": items,
        "safe": bool(items) and all(rel == ".env" for rel, _ in items),
        "area": area,
        "file": file,
    }


def ensure_dirs():
    DATA_DIR.mkdir(mode=0o700, exist_ok=True)
    REPORTS_DIR.mkdir(exist_ok=True)
    BACKUPS_DIR.mkdir(exist_ok=True)


def now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def slug(value):
    return re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")


def env_value(key):
    return dotenv_values(ENV_FILE).get(key) or ""