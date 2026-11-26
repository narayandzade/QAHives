from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import TestCase
from app.schemas.pointers import cases, group_of


def seed_test_cases(db: Session) -> int:
    existing = {row.code: row for row in db.scalars(select(TestCase))}
    changed = 0
    for item in cases().values():
        row = existing.get(item.code)
        if row is None:
            db.add(
                TestCase(
                    code=item.code,
                    group_code=group_of(item.code),
                    title=item.title,
                    expected=item.expected,
                    priority=item.priority,
                )
            )
            changed += 1
            continue
        if (row.group_code, row.title, row.expected, row.priority) != (
            group_of(item.code),
            item.title,
            item.expected,
            item.priority,
        ):
            row.group_code = group_of(item.code)
            row.title = item.title
            row.expected = item.expected
            row.priority = item.priority
            changed += 1
    if changed:
        db.commit()
    return changed