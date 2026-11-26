
import os
import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_
from sqlalchemy.orm import Session

from app.core.security import DUMMY_HASH, hash_password, verify_password
from app.models.user import User

MAX_ATTEMPTS = 5
LOCK_MINUTES = 15
ROLES = ("admin", "user")
USERNAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{2,31}$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")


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


def now():
    return datetime.now(timezone.utc).replace(tzinfo=None)


def initials_of(user):
    words = (user.full_name or user.username).replace(".", " ").replace("_", " ").replace("-", " ").split()
    if len(words) >= 2:
        return (words[0][0] + words[1][0]).upper()
    return (words[0][:2] if words else "?").upper()


def identity(user):
    return Identity(
        id=user.id,
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        initials=initials_of(user),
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
    user = db.query(User).filter(or_(User.username == ident, User.email == ident)).first()
    if user is None:
        verify_password(password, DUMMY_HASH)
        return None, "Invalid username or password."
    if user.locked_until and user.locked_until > now():
        minutes = int((user.locked_until - now()).total_seconds() // 60) + 1
        return None, f"Too many failed attempts. Try again in {minutes} min."
    if not verify_password(password, user.password_hash):
        user.failed_attempts = (user.failed_attempts or 0) + 1
        if user.failed_attempts >= MAX_ATTEMPTS:
            user.locked_until = now() + timedelta(minutes=LOCK_MINUTES)
            user.failed_attempts = 0
        db.commit()
        return None, "Invalid username or password."
    if not user.is_active:
        return None, "This account is disabled. Contact an administrator."
    user.failed_attempts = 0
    user.locked_until = None
    user.last_login_at = now()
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
    user.full_name = values["full_name"]
    user.username = values["username"]
    user.email = values["email"]
    user.role = values["role"]
    user.is_active = values["is_active"]
    if password:
        user.password_hash = hash_password(password)
        user.failed_attempts = 0
        user.locked_until = None
    db.commit()
    return user


def active_admins(db: Session):
    return db.query(func.count(User.id)).filter(User.role == "admin", User.is_active.is_(True)).scalar() or 0


def would_remove_last_admin(db: Session, user):
    return user.role == "admin" and user.is_active and active_admins(db) <= 1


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
    return {
        "id": user.id,
        "username": user.username,
        "email": user.email,
        "full_name": user.full_name or user.username,
        "role": user.role,
        "is_active": user.is_active,
        "locked": bool(user.locked_until and user.locked_until > now()),
        "initials": initials_of(user),
        "tone": user.id % 6,
        "last_login": ago(user.last_login_at),
        "created": user.created_at.strftime("%d %b %Y") if user.created_at else "",
        "is_self": user.id == me_id,
    }


def ensure_admin(db: Session):
    if db.query(func.count(User.id)).scalar():
        return
    username = os.environ.get("ADMIN_USERNAME", "admin").strip().lower()
    email = os.environ.get("ADMIN_EMAIL", "narayan.z@supporthives.com").strip().lower()
    password = os.environ.get("ADMIN_PASSWORD", "")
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
