import re
from urllib.parse import urlparse

from tests.helpers.ai.models import PAYMENT_BUTTON

LITERAL_CARD = re.compile(r"(?:\d[ -]?){13,19}")
NEEDS_ELEMENT = ("click", "fill", "select", "check", "press_enter")


def control_text(control):
    return " ".join(str(control.get(key, "")) for key in ("text", "label", "name", "placeholder"))


def violation(page, goal, args, control):
    kind = args.get("action")
    if kind in NEEDS_ELEMENT and control is None:
        return "unknown element id"
    if kind == "goto":
        target = urlparse(str(args.get("url", "")))
        if target.scheme not in ("http", "https") or target.netloc != urlparse(page.url).netloc:
            return "navigation outside the site is not allowed"
        return None
    if kind == "fill" and LITERAL_CARD.search(str(args.get("value", ""))):
        return "literal card numbers are not allowed, use a placeholder"
    if kind in ("click", "press_enter") and control is not None:
        text = control_text(control)
        if goal.forbid.search(text):
            return f"forbidden control: {text[:40]}"
        if not goal.allow_payment and PAYMENT_BUTTON.search(text):
            return f"payment controls are not allowed in this goal: {text[:40]}"
    return None