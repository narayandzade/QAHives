from sqlalchemy import Boolean, Enum, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base

PRIORITIES = ("P0", "P1", "P2")

GROUP_TITLES = {
    "LOG": "Login",
    "REG": "Register and email verification",
    "CON": "Contact us",
    "PRD": "Product and listing",
    "CRT": "Cart",
    "SVC": "Service page",
    "CHK": "Checkout",
    "PAY": "Payment full flow",
    "PSU": "Payment success",
    "PFL": "Payment failure",
    "CCH": "Currency change",
    "CDF": "Available and default currency",
}


class TestCase(Base):
    __test__ = False
    __tablename__ = "test_cases"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    group_code: Mapped[str] = mapped_column(String(8))
    title: Mapped[str] = mapped_column(String(200))
    expected: Mapped[str] = mapped_column(String(255))
    priority: Mapped[str] = mapped_column(Enum(*PRIORITIES, name="test_priority"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)