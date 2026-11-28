from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import TestGroup

ORDER_STEP = 10


def group_titles(db: Session, active_only: bool = False) -> dict[str, str]:
    query = select(TestGroup.code, TestGroup.title).order_by(TestGroup.sort_order, TestGroup.code)
    if active_only:
        query = query.where(TestGroup.is_active.is_(True))
    return {code: title for code, title in db.execute(query)}


def ensure_group(db: Session, code: str) -> TestGroup:
    group = db.get(TestGroup, code)
    if group is None:
        last = db.scalar(select(func.max(TestGroup.sort_order))) or 0
        group = TestGroup(code=code, title=code, sort_order=last + ORDER_STEP)
        db.add(group)
        db.flush()
    return group