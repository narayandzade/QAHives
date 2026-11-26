"""Fill any form with QA test data, based on what each field looks like."""
import os

TEXT_INPUTS = (
    "input:not([type=hidden]):not([type=submit]):not([type=button]):not([type=image])"
    ":not([type=reset]):not([type=file]):not([type=checkbox]):not([type=radio]), textarea"
)


def identity():
    return os.environ.get("QA_FIRST_NAME", "Micky"), os.environ.get("QA_LAST_NAME", "Mouse Dev")


def fill_form(form, email=None, password=None, message="QA automated test message"):
    first, last = identity()
    fields = form.locator(TEXT_INPUTS)
    for i in range(fields.count()):
        el = fields.nth(i)
        if not el.is_visible() or not el.is_editable():
            continue
        attrs = " ".join(
            filter(None, [el.get_attribute(a) for a in ("name", "id", "placeholder", "autocomplete")])
        ).lower()
        if "captcha" in attrs:
            continue
        kind = (el.get_attribute("type") or "text").lower()
        tag = el.evaluate("e => e.tagName.toLowerCase()")
        if kind == "password":
            value = password
        elif kind == "email" or "email" in attrs:
            value = email
        elif any(k in attrs for k in ("first", "fname", "given")):
            value = first
        elif any(k in attrs for k in ("last", "lname", "surname", "family")):
            value = last
        elif kind == "tel" or "phone" in attrs or "mobile" in attrs:
            value = "5551234567"
        elif tag == "textarea" or "message" in attrs:
            value = message
        elif "subject" in attrs:
            value = "QA test"
        elif "name" in attrs:
            value = f"{first} {last}"
        else:
            value = None
        if value is not None:
            el.fill(value)

    boxes = form.locator("input[type=checkbox]")
    for i in range(boxes.count()):
        box = boxes.nth(i)
        label = " ".join(filter(None, [box.get_attribute("name"), box.get_attribute("id")])).lower()
        needed = box.get_attribute("required") is not None or any(
            k in label for k in ("term", "agree", "policy", "privacy", "consent")
        )
        if needed and box.is_visible() and not box.is_checked():
            box.check()
