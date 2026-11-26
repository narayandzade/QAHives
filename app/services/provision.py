import re
import sys

import httpx
from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.seed import seed_test_cases
from app.models import Project, TestCase
from app.schemas.pointers import CAPTCHA_FEATURE_POINTERS, cases, group_of
from app.schemas.site import (
    DEFAULT_PATHS,
    DEFAULT_SELECTORS,
    FEATURE_PATHS,
    FEATURE_SELECTORS,
    GROUP_FEATURE,
    MAIL_POINTERS,
)
from app.services.discover import discover, save
from app.services.site_config import ensure_register, set_pointers

LOGIN_ENV = {"email": "QA_USER_EMAIL", "password": "QA_USER_PASSWORD"}
MAIL_PROVIDERS = ("mailpit", "imap")
CAPTCHA_MARKERS = (
    ("hcaptcha", re.compile(r"hcaptcha\.com|h-captcha", re.I)),
    ("turnstile", re.compile(r"challenges\.cloudflare\.com/turnstile|cf-turnstile", re.I)),
    ("recaptcha-v3", re.compile(r"recaptcha/api\.js\?render=", re.I)),
    ("recaptcha-v2", re.compile(r"google\.com/recaptcha|g-recaptcha", re.I)),
)


def detect_captcha(base, paths):
    for key in ("login", "register", "contact"):
        path = paths.get(key)
        if not path:
            continue
        try:
            html = httpx.get(base + path, timeout=20, follow_redirects=True).text
        except Exception:
            continue
        for name, pattern in CAPTCHA_MARKERS:
            if pattern.search(html):
                return name
    return None


def compute_features(paths, selectors):
    all_paths = {**DEFAULT_PATHS, **paths}
    all_selectors = {**DEFAULT_SELECTORS, **selectors}
    features = []
    for feature, needed_paths in FEATURE_PATHS.items():
        needed_selectors = FEATURE_SELECTORS.get(feature, [])
        if all(key in all_paths for key in needed_paths) and all(key in all_selectors for key in needed_selectors):
            features.append(feature)
    return features


def runnable_codes(db, features, has_mail, has_captcha):
    active = set(db.scalars(select(TestCase.code).where(TestCase.is_active.is_(True))))
    codes = []
    for code, item in cases().items():
        if code not in active or item.manual:
            continue
        feature = GROUP_FEATURE.get(group_of(code))
        if feature is not None and feature not in features:
            continue
        if code in MAIL_POINTERS and not has_mail:
            continue
        if code in CAPTCHA_FEATURE_POINTERS and not has_captcha:
            continue
        codes.append(code)
    return codes


def provision(slug, force=False):
    with SessionLocal() as db:
        seed_test_cases(db)
        project = db.scalar(select(Project).where(Project.slug == slug))
        if project is None:
            return f"{slug}: not found"
        cfg = dict(project.config or {})
        base = project.base_url.rstrip("/")
        locked_keys = set(cfg.get("locked", []))
        locked_paths = {k: v for k, v in (cfg.get("paths") or {}).items() if f"paths.{k}" in locked_keys}
        configured = bool(cfg.get("features"))
        ensure_register(db, project)

    if configured and not force:
        return f"{slug}: already configured"

    paths, selectors = discover(base, locked_paths)
    save(slug, paths, selectors, False)
    captcha = detect_captcha(base, paths)

    with SessionLocal() as db:
        project = db.scalar(select(Project).where(Project.slug == slug))
        cfg = dict(project.config or {})
        features = compute_features(cfg.get("paths") or {}, cfg.get("selectors") or {})
        if captcha:
            features.append("captcha")
            cfg["captcha"] = {"type": captcha, "test_mode": True}
        cfg["features"] = features
        cfg.setdefault("login_env", LOGIN_ENV)
        cfg.setdefault("ignore_console", [])
        project.config = cfg
        db.commit()
        has_mail = (cfg.get("mail") or {}).get("provider") in MAIL_PROVIDERS
        codes = runnable_codes(db, features, has_mail, bool(captcha))
        set_pointers(db, project, codes)
        return f"{slug}: configured, features={features}, captcha={captcha}, pointers={len(codes)}"


def main():
    args = sys.argv[1:]
    force = "--force" in args
    slugs = [a for a in args if not a.startswith("--")]
    if "--all" in args:
        with SessionLocal() as db:
            slugs = list(db.scalars(select(Project.slug).where(Project.is_active.is_(True))))
    for slug in slugs:
        print(provision(slug, force))


if __name__ == "__main__":
    main()