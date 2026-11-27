import re

from tests.helpers.auth import qa_user
from tests.helpers.checkout import billing_data, card_data

TOKEN = re.compile(r"\{\{([A-Z0-9_]+)\}\}")
BILLING_KEYS = {
    "EMAIL": "email",
    "PHONE": "phone",
    "FIRST_NAME": "first",
    "LAST_NAME": "last",
    "FULL_NAME": "name",
    "ADDRESS": "address",
    "ADDRESS2": "address2",
    "CITY": "city",
    "STATE": "state",
    "ZIP": "zip",
    "COUNTRY": "country",
    "NEW_PASSWORD": "password",
}
CARD_KEYS = {"CARD_NUMBER": "number", "CARD_EXPIRY": "expiry", "CARD_CVV": "cvv", "CARD_HOLDER": "holder"}
LOGIN_KEYS = ("LOGIN_EMAIL", "LOGIN_PASSWORD")


def available(allow_card):
    keys = sorted(BILLING_KEYS) + list(LOGIN_KEYS)
    if allow_card:
        keys += sorted(CARD_KEYS)
    return keys


def resolve_key(key, allow_card):
    if key in BILLING_KEYS:
        return billing_data().get(BILLING_KEYS[key])
    if key in LOGIN_KEYS:
        email, password = qa_user()
        return email if key == "LOGIN_EMAIL" else password
    if allow_card and key in CARD_KEYS:
        return card_data().get(CARD_KEYS[key])
    return None


def substitute(value, allow_card):
    missing = []

    def replace(match):
        resolved = resolve_key(match.group(1), allow_card)
        if not resolved:
            missing.append(match.group(1))
            return ""
        return resolved

    return TOKEN.sub(replace, value or ""), missing