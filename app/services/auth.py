import math
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any

from dotenv import dotenv_values
from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.security import DUMMY_HASH, hash_password, verify_password
from app.models.user import User

MAX_ATTEMPTS = 5
LOCK_MINUTES = 5
ROLES = ("admin", "user")
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


@dataclass(frozen=True)
class Identity:
    id: int
    username: str
    email: str
    full_name: str
    role: str
    initials: str

    @property
    def is_admin(self):
        return self.role == "admin"


@lru_cache(maxsize=1)
def dotenv_data():
    if not ENV_FILE.exists():
        return {}
    return {key: value for key, value in dotenv_values(ENV_FILE).items() if value is not None}


def env_value(name, default=""):
    value = os.environ.get(name)
    if value is None:
        value = dotenv_data().get(name)
    return default if value is None else value


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def initials_of(user):
    account: Any = user
    words = (account.full_name or account.username).replace(".", " ").replace("_", " ").replace("-", " ").split()
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return (words[0][:2] if words else "?").upper()


def identity(user):
    account: Any = user
    return Identity(
        id=account.id,
        username=account.username,
        email=account.email,
        full_name=account.full_name,
        role=account.role,
        initials=initials_of(account),
    )


def clean(form):
    return {
        "full_name": " ".join(str(form.get("full_name", "")).split()),
        "username": str(form.get("username", "")).strip().lower(),
        "email": str(form.get("email", "")).strip().lower(),
        "role": str(form.get("role", "")).strip().lower() or "user",
        "is_active": bool(form.get("is_active")),
    }


def password_error(password):
    if len(password) < 8:
        return "Use at least 8 characters."
    if len(password) > 128:
        return "Use 128 characters or fewer."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Include at least one letter and one number."
    return None


def validate(db: Session, values, password, confirm, target=None, require_password=False):
    errors = {}
    if not 2 <= len(values["full_name"]) <= 80:
        errors["full_name"] = "Enter a name between 2 and 80 characters."
    if not USERNAME_RE.match(values["username"]):
        errors["username"] = "3 to 32 characters: letters, numbers, dot, dash or underscore."
    else:
        query = db.query(User.id).filter(User.username == values["username"])
        if target is not None:
            query = query.filter(User.id != target.id)
        if query.first():
            errors["username"] = "This username is already taken."
    if len(values["email"]) > 255 or not EMAIL_RE.match(values["email"]):
        errors["email"] = "Enter a valid email address."
    else:
        query = db.query(User.id).filter(User.email == values["email"])
        if target is not None:
            query = query.filter(User.id != target.id)
        if query.first():
            errors["email"] = "This email is already in use."
    if values["role"] not in ROLES:
        errors["role"] = "Choose a valid role."
    if require_password or password or confirm:
        problem = password_error(password)
        if problem:
            errors["password"] = problem
        elif password != confirm:
            errors["confirm"] = "Passwords do not match."
    return errors


def authenticate(db: Session, identifier, password):
    ident = identifier.strip().lower()
    # Row lock so concurrent bad attempts cannot undercount failed_attempts.
    user = (
        db.query(User)
        .filter(or_(User.username == ident, User.email == ident))
        .with_for_update()
        .first()
    )
    if user is None:
        verify_password(password, DUMMY_HASH)
        return None, "Invalid username or password."
    account: Any = user
    current = now()
    if account.locked_until and account.locked_until > current:
        db.rollback()
        minutes = math.ceil((account.locked_until - current).total_seconds() / 60)
        return None, f"Too many failed attempts. Try again in {minutes} min."
    if not verify_password(password, account.password_hash):
        account.failed_attempts = (account.failed_attempts or 0) + 1
        if account.failed_attempts >= MAX_ATTEMPTS:
            account.locked_until = now() + timedelta(minutes=LOCK_MINUTES)
            account.failed_attempts = 0
        db.commit()
        return None, "Invalid username or password."
    if not account.is_active:
        db.rollback()
        return None, "This account is disabled. Contact an administrator."
    account.failed_attempts = 0
    account.locked_until = None
    account.last_login_at = now()
    db.commit()
    return user, None


def create_user(db: Session, values, password):
    user = User(
        full_name=values["full_name"],
        username=values["username"],
        email=values["email"],
        role=values["role"],
        is_active=values["is_active"],
        password_hash=hash_password(password),
        failed_attempts=0,
        locked_until=None,
        last_login_at=None,
    )
    db.add(user)
    db.commit()
    return user


def update_user(db: Session, user, values, password):
    account: Any = user
    account.full_name = values["full_name"]
    account.username = values["username"]
    account.email = values["email"]
    account.role = values["role"]
    account.is_active = values["is_active"]
    if password:
        account.password_hash = hash_password(password)
        account.failed_attempts = 0
        account.locked_until = None
    db.commit()
    return user


def set_active(db: Session, user, active):
    account: Any = user
    account.is_active = bool(active)
    db.commit()
    return user


def active_admins(db: Session):
    return db.query(func.count(User.id)).filter(User.role == "admin", User.is_active.is_(True)).scalar() or 0


def would_remove_last_admin(db: Session, user):
    account: Any = user
    return account.role == "admin" and bool(account.is_active) and active_admins(db) <= 1


def ago(moment):
    if not moment:
        return "Never"
    seconds = int((now() - moment).total_seconds())
    if seconds < 60:
        return "Just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    if seconds < 86400 * 14:
        return f"{seconds // 86400} d ago"
    return moment.strftime("%d %b %Y")


def row(user, me_id):
    account: Any = user
    return {
        "id": account.id,
        "username": account.username,
        "email": account.email,
        "full_name": account.full_name or account.username,
        "role": account.role,
        "is_active": account.is_active,
        "locked": bool(account.locked_until and account.locked_until > now()),
        "initials": initials_of(account),
        "tone": account.id % 6,
        "last_login": ago(account.last_login_at),
        "created": account.created_at.strftime("%d %b %Y") if account.created_at else "",
        "is_self": account.id == me_id,
    }


def sync_admin(db: Session, username, email, password):
    user = db.query(User).filter(or_(User.username == username, User.email == email)).first()
    if user is None:
        return False
    account: Any = user
    changed = False
    if not verify_password(password, account.password_hash):
        account.password_hash = hash_password(password)
        changed = True
    if account.failed_attempts or account.locked_until:
        account.failed_attempts = 0
        account.locked_until = None
        changed = True
    if not account.is_active:
        account.is_active = True
        changed = True
    if account.role != "admin":
        account.role = "admin"
        changed = True
    if changed:
        db.commit()
    return changed


def ensure_admin(db: Session):
    username = env_value("ADMIN_USERNAME", "admin").strip().lower() or "admin"
    email = env_value("ADMIN_EMAIL", "admin@example.com").strip().lower()
    password = env_value("ADMIN_PASSWORD", "")
    has_users = bool(db.query(func.count(User.id)).scalar())
    if has_users:
        if password and sync_admin(db, username, email, password):
            print(f"[auth] Admin '{username}' synced from ADMIN_PASSWORD")
        return
    generated = not password
    if generated:
        password = secrets.token_urlsafe(12)
    create_user(
        db,
        {"full_name": "Administrator", "username": username, "email": email, "role": "admin", "is_active": True},
        password,
    )
    if generated:
        print(f"[auth] Created admin '{username}' with password: {password}")
    else:
        print(f"[auth] Created admin '{username}' from ADMIN_PASSWORD")