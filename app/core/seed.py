"""Idempotent seed: syncs test groups and test cases from the suite into the DB."""

import json
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import TestCase, TestGroup
from app.schemas.pointers import cases, group_of

GROUPS_FILE = Path(__file__).resolve().parents[2] / "tests" / "suite" / "groups.json"
TITLE_MAX = 120
ORDER_STEP = 10


def load_group_defaults() -> dict[str, dict]:
    """Read optional group metadata. A missing or broken file is not an error."""
    try:
        raw = json.loads(GROUPS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(raw, dict):
        return {}
    defaults = {}
    for code, meta in raw.items():
        if isinstance(meta, str):
            meta = {"title": meta}
        if not isinstance(meta, dict):
            continue
        title = meta.get("title")
        order = meta.get("order")
        defaults[str(code).strip().upper()] = {
            "title": title.strip()[:TITLE_MAX] if isinstance(title, str) and title.strip() else None,
            "order": order if isinstance(order, int) and not isinstance(order, bool) else None,
        }
    return defaults


def seed_test_groups(db: Session, codes: set[str]) -> int:
    """Create only the missing groups. Existing rows are never modified."""
    existing = set(db.scalars(select(TestGroup.code)))
    missing = codes - existing
    if not missing:
        return 0

    defaults = load_group_defaults()
    next_order = (db.scalar(select(func.max(TestGroup.sort_order))) or 0) + ORDER_STEP

    def sort_key(code):
        order = defaults.get(code, {}).get("order")
        return (order is None, order if order is not None else 0, code)

    for code in sorted(missing, key=sort_key):
        meta = defaults.get(code, {})
        order = meta.get("order")
        if order is None:
            order = next_order
            next_order += ORDER_STEP
        db.add(TestGroup(code=code, title=meta.get("title") or code, sort_order=order))
    db.flush()
    return len(missing)


def seed_test_cases(db: Session) -> int:
    """Sync groups and cases. Returns the number of rows inserted or updated."""
    items = [(item, group_of(item.code)) for item in cases().values()]
    changed = seed_test_groups(db, {group for _, group in items})

    existing = {row.code: row for row in db.scalars(select(TestCase))}
    for item, group in items:
        row = existing.get(item.code)
        if row is None:
            db.add(
                TestCase(
                    code=item.code,
                    group_code=group,
                    title=item.title,
                    expected=item.expected,
                    priority=item.priority,
                )
            )
            changed += 1
            continue
        if (row.group_code, row.title, row.expected, row.priority) != (
            group,
            item.title,
            item.expected,
            item.priority,
        ):
            row.group_code = group
            row.title = item.title
            row.expected = item.expected
            row.priority = item.priority
            changed += 1

    if changed:
        db.commit()
    return changed