import re
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Pattern

DEFAULT_FORBID = re.compile(r"log ?out|sign ?out|delete (my )?account|deactivate|unsubscribe", re.IGNORECASE)
PAYMENT_BUTTON = re.compile(
    r"pay now|place order|complete (order|purchase)|confirm (and pay|order)|submit (payment|order)|make payment|pay securely",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Goal:
    name: str
    instruction: str
    verify: Callable
    max_steps: int = 14
    forbid: Pattern = DEFAULT_FORBID
    allow_card: bool = False
    allow_payment: bool = False


@dataclass
class Observation:
    url: str
    title: str
    text: str
    controls: Dict[int, dict]
    frames: dict
    signature: str


@dataclass
class Outcome:
    success: bool
    reason: str
    steps: List[str] = field(default_factory=list)
    calls: int = 0