import json
import os
import re

import pytest

from tests.helpers.shop import (
    ACTIONS_JS,
    CHECKOUT_HINTS,
    CHECKOUT_WEIGHTS,
    LEAK_TEXT,
    LOGIN_PATH,
    SET_QTY_JS,
    TOL,
    add_product,
    amounts_in,
    badge,
    body_text,
    click_selector,
    console_failure,
    evaluate,
    failures,
    find_row,
    flow_info,
    goto,
    grand,
    js,
    mark_bad,
    needles,
    ok,
    open_cart,
    path_of,
    pause,
    pick,
    project_path,
    rank_actions,
    raw_text,
    read_totals,
    readable,
    require_rows,
    server_console,
    settle,
    shop,
    sign_in,
    similar,
    track,
    watch_console,
)

HOLDER = "Mickey Mouse Dev"
FIRST_NAME = "Mickey"
LAST_NAME = "Mouse Dev"
BAD_CARD_NUMBER = "4111111111111112"
EXPIRED_EXPIRY = "01/29"

CARD_KEY = re.compile(r"card|\bcc\b|cvv|cvc|csc|expir|security code", re.IGNORECASE)
SKIP_KEY = re.compile(
    r"coupon|promo|voucher|discount|gift|search|newsletter|subscribe|captcha|\botp\b|company|organi[sz]ation"
    r"|user ?name|\bgst\b|\bvat\b|\bnotes?\b|comment|instruction",
    re.IGNORECASE,
)
TERMS = re.compile(r"term|agree|accept|condition|policy|privacy", re.IGNORECASE)
CARD_METHOD = re.compile(r"card|citi|credit|debit|visa|master|online|gateway|pay ?now", re.IGNORECASE)
OTHER_METHOD = re.compile(
    r"cash|\bcod\b|delivery|transfer|cheque|\bcheck\b|paypal|upi|wallet|net ?banking|klarna|afterpay|google|apple",
    re.IGNORECASE,
)
PAY_SKIP = re.compile(
    r"paypal|google ?pay|apple ?pay|gpay|upi|wallet|\bcod\b|cash|shopping|back|return|login|sign in|apply|coupon",
    re.IGNORECASE,
)
SUCCESS_TEXT = re.compile(
    r"thank you for (your|the) (order|purchase|payment)|thanks for your (order|purchase)"
    r"|order (has been |was |is )?(placed|received|confirmed|successful|completed?)"
    r"|payment (was |is |has been )?(successful|received|completed?|confirmed)"
    r"|(your )?order (number|id|no\.?)\s*[:#]",
    re.IGNORECASE,
)
REJECT = re.compile(
    r"declin|fail|invalid|incorrect|reject|not (authori[sz]ed|accepted|valid|allowed)|unable to|error|try again"
    r"|expired|insufficient|check (your|the)|required|enter (a |your )?valid|please (enter|fill|provide|select|choose)"
    r"|cannot be (empty|blank)|can'?t be blank|incomplete|must (be|match)|is not|too short",
    re.IGNORECASE,
)
EMAIL_MESSAGE = re.compile(r"valid e-?mail|e-?mail.*(invalid|valid|format)|invalid.*e-?mail", re.IGNORECASE)
ORDER_NO = re.compile(
    r"order\s*(?:number|id|no\.?|ref(?:erence)?)\s*[:#\-]?\s*(?:is\s+)?#?\s*([A-Z0-9][A-Z0-9\-]{2,})"
    r"|order\s*#\s*([A-Z0-9][A-Z0-9\-]{2,})",
    re.IGNORECASE,
)

PAY_WEIGHTS = {
    "pay now": 10,
    "place order": 10,
    "complete order": 10,
    "complete purchase": 10,
    "confirm and pay": 10,
    "submit payment": 10,
    "make payment": 10,
    "pay securely": 10,
    "confirm order": 9,
    "submit order": 9,
    "proceed to payment": 8,
    "continue to payment": 8,
    "order now": 6,
    "pay": 6,
    "submit": 4,
    "continue": 3,
}

# ---------------------------------------------------------------------------
# Cart popup / modal / drawer handling (works for sites with or without a cart page)
# ---------------------------------------------------------------------------

POPUP_ADD = re.compile(r"add(ed)? to (cart|bag|basket|trolley)|buy now|add item|^add$", re.IGNORECASE)
POPUP_ADD_SKIP = re.compile(r"wish ?list|compare|favou?rite|save for later|notify|remind", re.IGNORECASE)
POPUP_VIEW_CART = re.compile(
    r"view (my |your )?(shopping )?(cart|bag|basket)|go to (my |your )?(shopping )?(cart|bag|basket)"
    r"|open (the )?(cart|bag|basket)|see (my |your )?(cart|bag|basket)|^(shopping )?(cart|bag|basket)$",
    re.IGNORECASE,
)
POPUP_CHECKOUT = re.compile(
    r"check ?out|proceed to (check ?out|payment|pay)|go to check ?out|continue to check ?out|secure check ?out",
    re.IGNORECASE,
)

OVERLAY_SELECTOR = ", ".join(
    [
        "[role='dialog']",
        "[aria-modal='true']",
        ".modal",
        ".modal-dialog",
        ".popup",
        "[class*='modal' i]",
        "[class*='popup' i]",
        "[class*='drawer' i]",
        "[class*='minicart' i]",
        "[class*='mini-cart' i]",
        "[class*='sidecart' i]",
        "[class*='side-cart' i]",
        "[class*='cart-modal' i]",
        "[class*='quickview' i]",
        "[class*='quick-view' i]",
        ".swal2-popup",
        ".mfp-content",
        ".fancybox-content",
        ".featherlight-content",
    ]
)

_ROOTS_JS = (
    "const roots = [];\n"
    "const addRoot = (e) => { if (e && !roots.includes(e) && !e.closest('header, nav, footer') && vis(e)) roots.push(e); };\n"
    "document.querySelectorAll(" + json.dumps(OVERLAY_SELECTOR) + ").forEach(addRoot);\n"
    r"""
document.querySelectorAll('div, aside, section, form').forEach(e => {
  const st = getComputedStyle(e);
  if (st.position !== 'fixed') return;
  const r = e.getBoundingClientRect();
  if (r.width < 150 || r.height < 100) return;
  addRoot(e);
});
"""
)

OVERLAY_ACTIONS_JS = js("", _ROOTS_JS + r'''
const out = [];
const seen = new Set();
roots.forEach(root => {
  root.querySelectorAll("button, a, input[type='submit'], input[type='button'], [role='button']").forEach(e => {
    if (!vis(e) || e.disabled) return;
    const text = clean(e.innerText || e.value || e.getAttribute('aria-label') || e.title || '');
    const s = sel(e);
    if (!text || seen.has(s)) return;
    seen.add(s);
    out.push({sel: s, text: text.slice(0, 80)});
  });
});
return out;
''')

OVERLAY_SELECTS_JS = js("", _ROOTS_JS + r'''
const out = [];
const seen = new Set();
roots.forEach(root => {
  root.querySelectorAll('select').forEach(e => {
    if (!vis(e) || e.disabled || e.value) return;
    const s = sel(e);
    if (seen.has(s)) return;
    seen.add(s);
    out.push(s);
  });
});
return out;
''')

EXP = (
    ":not([name*='month' i]):not([name*='year' i]):not([id*='month' i]):not([id*='year' i])"
    ":not([autocomplete*='month']):not([autocomplete*='year'])"
)
CARD_SELECTORS = {
    "number": ", ".join(
        [
            "input[autocomplete='cc-number']",
            "input[name*='cardnumber' i]",
            "input[name*='card_number' i]",
            "input[name*='card-number' i]",
            "input[name*='cardno' i]",
            "input[id*='cardnumber' i]",
            "input[id*='card_number' i]",
            "input[id*='card-number' i]",
            "input[placeholder*='card number' i]",
            "input[aria-label*='card number' i]",
            "input[name='number']",
            "input[data-elements-stable-field-name='cardNumber']",
        ]
    ),
    "expiry": ", ".join(
        [
            "input[autocomplete='cc-exp']",
            "input[name*='expir' i]" + EXP,
            "input[id*='expir' i]" + EXP,
            "input[name*='exp' i][name*='date' i]" + EXP,
            "input[placeholder*='MM' i][placeholder*='YY' i]",
            "input[aria-label*='expir' i]" + EXP,
            "input[data-elements-stable-field-name='cardExpiry']",
        ]
    ),
    "month": ", ".join(
        [
            "select[autocomplete='cc-exp-month']",
            "input[autocomplete='cc-exp-month']",
            "select[name*='exp' i][name*='month' i]",
            "select[id*='exp' i][id*='month' i]",
            "input[name*='exp' i][name*='month' i]",
            "input[id*='exp' i][id*='month' i]",
        ]
    ),
    "year": ", ".join(
        [
            "select[autocomplete='cc-exp-year']",
            "input[autocomplete='cc-exp-year']",
            "select[name*='exp' i][name*='year' i]",
            "select[id*='exp' i][id*='year' i]",
            "input[name*='exp' i][name*='year' i]",
            "input[id*='exp' i][id*='year' i]",
        ]
    ),
    "cvv": ", ".join(
        [
            "input[autocomplete='cc-csc']",
            "input[name*='cvv' i]",
            "input[name*='cvc' i]",
            "input[name*='csc' i]",
            "input[name*='cvn' i]",
            "input[id*='cvv' i]",
            "input[id*='cvc' i]",
            "input[placeholder*='cvv' i]",
            "input[placeholder*='cvc' i]",
            "input[name*='security' i][name*='code' i]",
            "input[data-elements-stable-field-name='cardCvc']",
        ]
    ),
    "holder": ", ".join(
        [
            "input[autocomplete='cc-name']",
            "input[name*='cardholder' i]",
            "input[name*='card_holder' i]",
            "input[name*='card-holder' i]",
            "input[name*='card_name' i]",
            "input[name*='card-name' i]",
            "input[name*='cardname' i]",
            "input[name*='name_on_card' i]",
            "input[name*='nameoncard' i]",
            "input[placeholder*='name on card' i]",
            "input[placeholder*='cardholder' i]",
            "input[id*='cardholder' i]",
            "input[id*='card_name' i]",
            "input[id*='card-name' i]",
        ]
    ),
}

INVALID_JS = (
    "() => Array.from(document.querySelectorAll('input:invalid, select:invalid, textarea:invalid'))"
    ".filter(el => el.offsetParent !== null).length"
)
EMAIL_INVALID_JS = "(s) => { const e = document.querySelector(s); return !!e && !e.checkValidity(); }"

FIELDS_JS = js("", r'''
const out = [];
document.querySelectorAll('input, select, textarea').forEach(e => {
  if (e.closest('header, nav, footer, [role=navigation]')) return;
  const type = (e.type || e.tagName).toLowerCase();
  const label = [...(e.labels || [])].map(l => l.innerText || '').join(' ');
  const box = type === 'checkbox' || type === 'radio';
  if (!vis(e) && !(box && e.labels && e.labels.length && vis(e.labels[0]))) return;
  if (['hidden', 'submit', 'button', 'image', 'file', 'reset'].includes(type)) return;
  const key = clean([e.name, e.id, e.placeholder, e.getAttribute('autocomplete'), e.getAttribute('aria-label'), label].join(' '));
  out.push({
    sel: sel(e),
    tag: e.tagName.toLowerCase(),
    type,
    key,
    required: !!(e.required || e.getAttribute('aria-required') === 'true'),
    value: String(e.value || ''),
    checked: !!e.checked
  });
});
return out;
''')

SELECT_JS = js("cfg", r'''
const el = document.querySelector(cfg.sel);
if (!el) return false;
const options = [...el.options].filter(o => o.value && !o.disabled && !/^(select|choose|please|--)/.test(clean(o.text)));
const want = clean(cfg.want || '');
const chosen = (want && options.find(o => clean(o.text) === want)) || (want && options.find(o => clean(o.text).includes(want))) || options[0];
if (!chosen) return false;
el.value = chosen.value;
el.dispatchEvent(new Event('input', {bubbles: true}));
el.dispatchEvent(new Event('change', {bubbles: true}));
return true;
''')

METHODS_JS = js("", r'''
const out = [];
document.querySelectorAll('input[type=radio]').forEach(r => {
  if (r.closest('header, nav, footer')) return;
  const label = (r.labels && r.labels[0]) ? r.labels[0] : (r.closest('label') || r.parentElement);
  if (!vis(r) && !(label && vis(label))) return;
  out.push({
    sel: sel(r),
    label: label && vis(label) ? sel(label) : null,
    text: clean((label ? label.innerText : '') || r.value || '').slice(0, 100),
    key: clean((r.name || '') + ' ' + (r.id || '') + ' ' + (r.value || '')),
    checked: r.checked
  });
});
return out;
''')


def card_data():
    return {
        "number": (os.getenv("QA_CARD_NUMBER") or "4555555555555550").strip(),
        "expiry": (os.getenv("QA_CARD_EXPIRY") or "12/29").strip(),
        "cvv": (os.getenv("QA_CARD_CVV") or "123").strip(),
        "holder": HOLDER,
    }


def billing_data():
    return {
        "email": (os.getenv("QA_USER_EMAIL") or "").strip() or "qa.checkout@example.com",
        "phone": (os.getenv("QA_PHONE") or "9999999999").strip(),
        "first": FIRST_NAME,
        "last": LAST_NAME,
        "name": HOLDER,
        "address": (os.getenv("QA_ADDRESS") or "12 Test Street").strip(),
        "address2": "Near Test Park",
        "city": (os.getenv("QA_CITY") or "Pune").strip(),
        "state": (os.getenv("QA_STATE") or "Maharashtra").strip(),
        "zip": (os.getenv("QA_ZIP") or "411001").strip(),
        "country": (os.getenv("QA_COUNTRY") or "India").strip(),
        "password": (os.getenv("QA_NEW_ACCOUNT_PASSWORD") or "Valid#Pass12345").strip(),
    }


def classify(key, type_):
    if type_ in ("hidden", "submit", "button", "image", "file", "checkbox", "radio"):
        return None
    if CARD_KEY.search(key) or SKIP_KEY.search(key):
        return None
    if type_ == "email" or re.search(r"e ?mail", key):
        return "email"
    if type_ == "tel" or re.search(r"phone|mobile|\btel\b|contact ?(no|number)", key):
        return "phone"
    if type_ == "password":
        return "password"
    if re.search(r"first ?name|\bfname\b|given", key):
        return "first"
    if re.search(r"last ?name|\blname\b|surname|family", key):
        return "last"
    if re.search(r"zip|postal|post ?code|pin ?code", key):
        return "zip"
    if re.search(r"\bcity\b|\btown\b", key):
        return "city"
    if re.search(r"country", key):
        return "country"
    if re.search(r"state|province|region", key):
        return "state"
    if re.search(r"address ?2|line ?2|apartment|\bapt\b|suite|\bunit\b|landmark", key):
        return "address2"
    if re.search(r"address|street|\baddr", key):
        return "address"
    if re.search(r"\bname\b", key):
        return "name"
    return None


def read_fields(page):
    fields = []
    for raw in evaluate(page, FIELDS_JS, None, []) or []:
        raw["key"] = re.sub(r"[_\-\[\]\.]+", " ", raw["key"])
        raw["kind"] = classify(raw["key"], raw["type"])
        fields.append(raw)
    return fields


def put_text(page, selector, value):
    try:
        page.fill(selector, value, timeout=3000)
    except Exception:
        evaluate(page, SET_QTY_JS, {"sel": selector, "value": value})


def set_select(page, selector, want):
    return evaluate(page, SELECT_JS, {"sel": selector, "want": want}, False)


def tick(page, selector):
    try:
        page.locator(selector).first.check(force=True, timeout=3000)
    except Exception:
        click_selector(page, selector)


def fill_billing(page, overrides=None):
    data = billing_data()
    data.update(overrides or {})
    fields = read_fields(page)
    country = next((f for f in fields if f["kind"] == "country" and f["tag"] == "select"), None)
    if country:
        set_select(page, country["sel"], data["country"])
        page.wait_for_timeout(800)
        settle(page)
        fields = read_fields(page)
    for field in fields:
        kind = field["kind"]
        if field["type"] == "checkbox":
            if TERMS.search(field["key"]) and not field["checked"]:
                tick(page, field["sel"])
            continue
        if field["type"] == "radio":
            continue
        if kind == "country" and field["tag"] == "select":
            continue
        if field["tag"] == "select":
            if kind or (field["required"] and not field["value"]):
                set_select(page, field["sel"], data.get(kind, ""))
            continue
        if kind is None:
            if (
                field["required"]
                and not field["value"]
                and field["type"] in ("text", "textarea")
                and not CARD_KEY.search(field["key"])
                and not SKIP_KEY.search(field["key"])
            ):
                put_text(page, field["sel"], "Test")
            continue
        if kind == "password" and not field["required"]:
            continue
        put_text(page, field["sel"], data[kind])
    settle(page)


def clear_billing(page):
    for field in read_fields(page):
        if field["kind"] and field["tag"] != "select" and field["type"] not in ("checkbox", "radio"):
            put_text(page, field["sel"], "")


def select_card_method(page):
    items = evaluate(page, METHODS_JS, None, []) or []
    methods = [
        item
        for item in items
        if (CARD_METHOD.search(item["text"]) or CARD_METHOD.search(item["key"]))
        and not OTHER_METHOD.search(item["text"] + " " + item["key"])
    ]
    if not methods:
        return False
    if any(item["checked"] for item in methods):
        return True
    target = methods[0]
    click_selector(page, target["label"] or target["sel"])
    pause(page)
    return True


def find_card_fields(page):
    found = {}
    for frame in page.frames:
        for kind, selector in CARD_SELECTORS.items():
            if kind in found:
                continue
            try:
                locator = frame.locator(selector)
                for index in range(min(locator.count(), 4)):
                    item = locator.nth(index)
                    if item.is_visible():
                        found[kind] = item
                        break
            except Exception:
                continue
    return found


def wait_card(page, seconds):
    for _ in range(int(seconds * 2)):
        fields = find_card_fields(page)
        if "number" in fields:
            return fields
        page.wait_for_timeout(500)
    return {}


def put_value(locator, value):
    has_digits = bool(re.search(r"\d", value))

    def normal(text):
        return re.sub(r"\D", "", text) if has_digits else text.strip().lower()

    try:
        locator.fill(value, timeout=4000)
    except Exception:
        pass
    try:
        done = normal(locator.input_value(timeout=1500)) == normal(value)
    except Exception:
        done = False
    if not done:
        try:
            locator.click(timeout=2000)
            locator.fill("", timeout=2000)
            locator.press_sequentially(value, delay=40)
        except Exception:
            pass


def set_part(locator, options, short, long):
    try:
        tag = locator.evaluate("e => e.tagName.toLowerCase()", timeout=2000)
    except Exception:
        tag = "input"
    if tag == "select":
        for value in options:
            for option in ({"value": value}, {"label": value}):
                try:
                    locator.select_option(timeout=1500, **option)
                    return
                except Exception:
                    continue
        return
    try:
        maxlength = locator.get_attribute("maxlength", timeout=1500)
    except Exception:
        maxlength = None
    put_value(locator, short if maxlength == "2" else long)


def expiry_text(locator, expiry):
    month, _, year = expiry.partition("/")
    try:
        placeholder = (locator.get_attribute("placeholder", timeout=1500) or "").lower()
    except Exception:
        placeholder = ""
    if "yyyy" in placeholder:
        year = "20" + year[-2:]
    return f"{month}/{year}"


def enter_card(fields, card):
    put_value(fields["number"], card["number"])
    month, _, year = card["expiry"].partition("/")
    if "expiry" in fields:
        put_value(fields["expiry"], expiry_text(fields["expiry"], card["expiry"]))
    else:
        if "month" in fields:
            set_part(fields["month"], [month, "Dec", "December"], month, month)
        if "year" in fields:
            set_part(fields["year"], ["20" + year[-2:], year[-2:]], year[-2:], "20" + year[-2:])
    if "cvv" in fields:
        put_value(fields["cvv"], card["cvv"])
    if "holder" in fields:
        put_value(fields["holder"], card["holder"])


def click_in(frame, selector):
    locator = frame.locator(selector).first
    try:
        locator.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    try:
        locator.click(timeout=5000)
        return True
    except Exception:
        try:
            locator.click(timeout=3000, force=True)
            return True
        except Exception:
            return False


def find_pay_action(page):
    for frame in page.frames:
        try:
            items = frame.evaluate(ACTIONS_JS, needles(PAY_WEIGHTS))
        except Exception:
            continue
        ranked = [
            item
            for item in rank_actions(items, PAY_WEIGHTS, allow=("main", "nav", "footer"))
            if not PAY_SKIP.search(item["text"])
        ]
        if ranked:
            return frame, ranked[0]
    return None, None


def press_pay(page):
    frame, item = find_pay_action(page)
    if not item:
        return False
    return click_in(frame, item["sel"])


def proceed_to_card(page, steps=4):
    fields = find_card_fields(page)
    for _ in range(steps):
        if "number" in fields:
            return fields
        if not press_pay(page):
            break
        pause(page)
        fields = wait_card(page, 12)
    return fields if "number" in fields else {}


def frames_lines(page):
    lines = set()
    for frame in page.frames:
        try:
            text = frame.locator("body").inner_text(timeout=1500)
        except Exception:
            continue
        lines.update(line.strip() for line in text.splitlines() if line.strip())
    return lines


def wait_outcome(page, baseline, seconds=45):
    for _ in range(int(seconds * 2)):
        try:
            lines = frames_lines(page)
            cards = find_card_fields(page)
        except Exception:
            page.wait_for_timeout(500)
            continue
        full = " ".join(lines)
        fresh = " ".join(sorted(lines - baseline))
        if not cards and SUCCESS_TEXT.search(full):
            return "success", full
        if REJECT.search(fresh):
            return "declined", fresh[:300]
        page.wait_for_timeout(500)
    return "unknown", " ".join(sorted(frames_lines(page)))[:300]


def submit_payment(page, fields, card):
    enter_card(fields, card)
    baseline = frames_lines(page)
    track(page)
    page._qa_failed.clear()
    if not press_pay(page):
        target = fields.get("cvv") or fields["number"]
        try:
            target.press("Enter", timeout=2000)
        except Exception:
            pass
    return baseline


def order_number(text):
    for match in ORDER_NO.finditer(text or ""):
        value = match.group(1) or match.group(2)
        if value and re.search(r"\d", value):
            return value
    return None


def where(page):
    return f"The browser is on {page.url.split('#')[0]}. Page text: {body_text(page)[:300]}"


def at_checkout(page):
    if find_card_fields(page):
        return True
    kinds = {field["kind"] for field in read_fields(page) if field["kind"]}
    return len(kinds & {"email", "phone", "first", "last", "name", "address", "city", "zip"}) >= 2


def checkout_urls(project):
    base = project.base_url.rstrip("/")
    paths = []
    for step in flow_info(project).get("steps") or []:
        if isinstance(step, dict) and step.get("step") in ("checkout", "payment") and step.get("path"):
            paths.append(step["path"])
    saved = project_path(project, "checkout")
    if saved:
        paths.append(saved)
    paths += ["/checkout", "/checkout/", "/payment"]
    return list(dict.fromkeys(base + (path if path.startswith("/") else "/" + path) for path in paths))


def go_checkout(page, project):
    if at_checkout(page):
        return True
    items = evaluate(page, ACTIONS_JS, needles(CHECKOUT_WEIGHTS, CHECKOUT_HINTS), []) or []
    for item in rank_actions(items, CHECKOUT_WEIGHTS, CHECKOUT_HINTS)[:3]:
        if not click_selector(page, item["sel"]):
            continue
        pause(page)
        if at_checkout(page):
            return True
        if LOGIN_PATH.search(path_of(page.url)):
            return False
    for url in checkout_urls(project):
        if not ok(goto(page, url)):
            continue
        if at_checkout(page):
            return True
        if LOGIN_PATH.search(path_of(page.url)):
            return False
    return False


def ensure_checkout(page, project):
    if go_checkout(page, project):
        return
    if LOGIN_PATH.search(path_of(page.url)):
        if getattr(page, "_qa_login_tried", False) or not sign_in(page, project):
            pytest.skip("Checkout needs a logged-in user and the QA login did not work")
        open_cart(page, project)
        if go_checkout(page, project):
            return
    pytest.fail(f"The checkout page could not be opened from the cart. {where(page)}", pytrace=False)


# ---------------------------------------------------------------------------
# Cart popup driver
# ---------------------------------------------------------------------------


def overlay_actions(page):
    """Visible buttons/links that live inside a modal, popup or drawer (not the site header)."""
    return evaluate(page, OVERLAY_ACTIONS_JS, None, []) or []


def first_match(items, pattern, skip=None):
    for item in items:
        text = item["text"]
        if pattern.search(text) and not (skip and skip.search(text)):
            return item
    return None


def choose_popup_options(page):
    """Pick the first valid option for any empty select (variant, size, licence...) inside the popup."""
    for selector in evaluate(page, OVERLAY_SELECTS_JS, None, []) or []:
        set_select(page, selector, "")
    return None


def drive_cart_popup(page, rounds=5):
    """
    Handles sites where add to cart opens a popup flow instead of using a cart page:
      quick-add popup  -> click its 'Add to cart'
      confirmation     -> click 'View cart' or 'Checkout' (never 'Continue shopping')
    Returns 'cart' / 'checkout' when a popup button led somewhere, 'added' when only the
    add button was pressed, or None when no popup was found.
    """
    state = None
    add_clicks = 0
    for _ in range(rounds):
        pause(page)
        items = overlay_actions(page)
        if not items:
            break
        view = first_match(items, POPUP_VIEW_CART)
        if view and click_selector(page, view["sel"]):
            pause(page)
            return "cart"
        checkout = first_match(items, POPUP_CHECKOUT)
        if checkout and click_selector(page, checkout["sel"]):
            pause(page)
            return "checkout"
        add = first_match(items, POPUP_ADD, POPUP_ADD_SKIP)
        if add and add_clicks < 2:
            choose_popup_options(page)
            if click_selector(page, add["sel"]):
                add_clicks += 1
                state = "added"
                page.wait_for_timeout(1000)
                settle(page)
                continue
        break
    return state


def add_for_checkout(page, project, found, card):
    evidence = add_product(page, project, found, card)
    trace = getattr(page, "_qa_trace", None) or {}
    if trace.get("direct"):
        return "direct"
    if not evidence and trace.get("issue_kind") == "auth":
        if not getattr(page, "_qa_login_tried", False) and sign_in(page, project):
            evidence = add_product(page, project, found, card)
            trace = getattr(page, "_qa_trace", None) or {}
            if trace.get("direct"):
                return "direct"
        if not evidence and trace.get("issue_kind") == "auth":
            pytest.skip(f"Adding to the cart needs a logged-in user and the QA login did not work: {trace['issue']}")
    if failures(page) or not evidence:
        mark_bad(found, card)
    assert not failures(page), f"Server error while adding '{card['title']}': {failures(page)}."
    assert evidence, f"Adding '{card['title']}' to the cart gave no sign of success. {where(page)}"
    return evidence


def fill_cart(page, project, found, card, attempts=2):
    """
    Adds the product and gets to a state where checkout can be opened.
    Returns (evidence, cart). cart is None when the site goes straight to checkout
    (Buy now, or a popup 'Checkout' button) so there is no cart page to read.
    """
    evidence, cart = None, None
    for _ in range(attempts):
        evidence = add_for_checkout(page, project, found, card)
        if evidence == "direct":
            return evidence, None
        drive_cart_popup(page)
        if at_checkout(page):
            return "popup-checkout", None
        cart = open_cart(page, project)
        if cart and cart.get("rows"):
            return evidence, cart
    return evidence, cart


def prepare_checkout(page, project):
    found = shop(page, project)
    card = pick(found, priced=True)[0]
    evidence, cart = fill_cart(page, project, found, card)
    if cart is not None:
        require_rows(page, found, cart, card, evidence)
    ensure_checkout(page, project)
    return {"found": found, "card": card, "cart": cart}


def reach_payment(page, project):
    context = prepare_checkout(page, project)
    fill_billing(page)
    select_card_method(page)
    fields = proceed_to_card(page)
    if "number" not in fields:
        pytest.fail(f"The Citigate card form was not found after filling the checkout details. {where(page)}", pytrace=False)
    context["fields"] = fields
    return context


def pay_with(page, project, **changes):
    context = reach_payment(page, project)
    card = card_data()
    card.update(changes)
    baseline = submit_payment(page, context["fields"], card)
    return context, wait_outcome(page, baseline, 60 if not changes else 30)


@pytest.mark.tid(
    "CHK-01",
    title="Open checkout from cart",
    expected="Checkout page loads with billing or card fields, a price, no server error",
    priority="P0",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_page_opens(page, project):
    console_errors = watch_console(page, project)

    prepare_checkout(page, project)
    text = body_text(page)

    serious = server_console(console_errors)
    assert not serious, console_failure("checkout page", serious)
    assert not failures(page), f"The checkout page triggered a server error: {failures(page)}."
    assert not LEAK_TEXT.search(text), f"An error page was shown at checkout. Page text: {text[:300]}"
    assert amounts_in(text), f"The checkout page shows no price or total. {where(page)}"


@pytest.mark.tid(
    "CHK-02",
    title="Order summary matches the cart",
    expected="Product name shown and checkout total not lower than the cart total",
    priority="P0",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_summary_matches_cart(page, project):
    context = prepare_checkout(page, project)
    cart = context["cart"]
    if cart is None:
        pytest.skip("The site goes straight to checkout (Buy now or a popup Checkout button), so there is no cart page to compare")
    card = context["card"]
    row = find_row(cart, card["title"])
    title = row["title"] if row else card["title"]
    text = raw_text(page)

    assert similar(title, body_text(page)), f"The product '{title}' is not shown in the checkout summary. {where(page)}"
    subtotal, total = read_totals(text)
    shown = total if total is not None else subtotal
    assert shown is not None, f"The checkout page shows no total or subtotal. {where(page)}"
    cart_total = grand(cart)
    if cart_total is not None:
        assert shown >= cart_total - TOL, f"The checkout total {shown} is lower than the cart total {cart_total}."


@pytest.mark.tid(
    "CHK-03",
    title="Empty required checkout fields",
    expected="Field-level validation shown, order not placed",
    priority="P0",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_empty_required_fields(page, project):
    prepare_checkout(page, project)
    clear_billing(page)
    baseline = frames_lines(page)

    assert press_pay(page), f"No place order or continue control was found at checkout. {where(page)}"
    page.wait_for_timeout(2000)
    lines = frames_lines(page)
    fresh = " ".join(sorted(lines - baseline))

    assert not (SUCCESS_TEXT.search(" ".join(lines)) and not find_card_fields(page)), (
        f"The empty checkout form looks accepted. {where(page)}"
    )
    shown = evaluate(page, INVALID_JS, None, 0) > 0 or REJECT.search(fresh)
    assert shown, f"Submitting the empty checkout form showed no field-level validation. {where(page)}"


@pytest.mark.tid(
    "CHK-04",
    title="Invalid email at checkout",
    expected="Email rejected with a message, order not placed",
    priority="P1",
    prod=True,
    feature="checkout",
)
@readable
def test_checkout_invalid_email(page, project):
    prepare_checkout(page, project)
    email = next((field for field in read_fields(page) if field["kind"] == "email"), None)
    if not email:
        pytest.skip("The checkout page has no email field")
    fill_billing(page, {"email": "not-an-email"})
    baseline = frames_lines(page)

    assert press_pay(page), f"No place order or continue control was found at checkout. {where(page)}"
    page.wait_for_timeout(2000)
    lines = frames_lines(page)
    fresh = " ".join(sorted(lines - baseline))

    assert not (SUCCESS_TEXT.search(" ".join(lines)) and not find_card_fields(page)), (
        f"The order was accepted with the email 'not-an-email'. {where(page)}"
    )
    invalid = evaluate(page, EMAIL_INVALID_JS, email["sel"], False)
    assert invalid or EMAIL_MESSAGE.search(fresh), (
        f"The email 'not-an-email' was not rejected with an email message. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-05",
    title="Card payment form shown",
    expected="Card number, expiry and CVV fields available for the Citigate gateway",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_card_form_shown(page, project):
    context = reach_payment(page, project)
    fields = context["fields"]
    text = body_text(page)

    assert not LEAK_TEXT.search(text), f"An error page was shown on the payment step. {where(page)}"
    assert "number" in fields, "The card number field is missing."
    assert "expiry" in fields or ("month" in fields and "year" in fields), "The card expiry field is missing."
    assert "cvv" in fields, "The card CVV field is missing."


@pytest.mark.tid(
    "CHK-06",
    title="Invalid card number",
    expected="Payment declined or rejected with a message, no order created",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_invalid_card_number(page, project):
    _, (status, text) = pay_with(page, project, number=BAD_CARD_NUMBER)

    assert status != "success", f"An order was confirmed with the invalid card number {BAD_CARD_NUMBER}. {where(page)}"
    assert status == "declined", (
        f"No decline or validation message was shown for the invalid card number {BAD_CARD_NUMBER}. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-07",
    title="Expired card",
    expected="Payment rejected with a message, no order created",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_expired_card(page, project):
    _, (status, text) = pay_with(page, project, expiry=EXPIRED_EXPIRY)

    assert status != "success", f"An order was confirmed with the expired date {EXPIRED_EXPIRY}. {where(page)}"
    assert status == "declined", (
        f"No decline or validation message was shown for the expired date {EXPIRED_EXPIRY}. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-08",
    title="Empty card fields",
    expected="Validation shown, no payment taken",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_empty_card_fields(page, project):
    reach_payment(page, project)
    baseline = frames_lines(page)

    assert press_pay(page), f"No pay control was found on the payment step. {where(page)}"
    status, text = wait_outcome(page, baseline, 15)

    assert status != "success", f"An order was confirmed with empty card fields. {where(page)}"
    assert status == "declined" or evaluate(page, INVALID_JS, None, 0) > 0, (
        f"Submitting empty card fields showed no validation. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-09",
    title="Successful payment with the Citigate test card",
    expected="Order confirmed with an order number, no server error",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_payment_success(page, project):
    _, (status, text) = pay_with(page, project)

    assert not failures(page), f"A server error occurred during payment: {failures(page)}."
    assert status == "success", f"The payment with the Citigate test card was not completed (status {status}). {where(page)}"
    assert order_number(text), f"The confirmation page shows no order number. {where(page)}"


@pytest.mark.tid(
    "CHK-10",
    title="Confirmation shows the ordered product and total",
    expected="Product name and an amount not lower than the product price shown",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_confirmation_content(page, project):
    context, (status, text) = pay_with(page, project)
    card = context["card"]

    assert status == "success", f"The payment was not completed (status {status}), so the confirmation cannot be checked. {where(page)}"
    assert similar(card["title"], text), f"The product '{card['title']}' is not shown on the confirmation page. {where(page)}"
    assert any(amount >= card["price"] - TOL for amount in amounts_in(text)), (
        f"The confirmation page shows no amount of at least the product price {card['price']}. {where(page)}"
    )


@pytest.mark.tid(
    "CHK-11",
    title="Cart emptied after successful order",
    expected="Cart has no items and the counter shows 0",
    priority="P0",
    feature="checkout",
    live="checkout",
)
@readable
def test_cart_empty_after_order(page, project):
    _, (status, text) = pay_with(page, project)

    assert status == "success", f"The payment was not completed (status {status}), so the cart cannot be checked. {where(page)}"
    cart = open_cart(page, project)
    assert not cart["rows"], f"The cart still holds items after the order was placed: {[row['title'] for row in cart['rows']]}."
    counter = badge(page)
    assert counter in (None, 0), f"The cart counter shows {counter} after the order was placed; expected 0."


@pytest.mark.tid(
    "CHK-12",
    title="Reload confirmation page",
    expected="No second payment request, no error page, same order number",
    priority="P1",
    feature="checkout",
    live="checkout",
)
@readable
def test_confirmation_reload_safe(page, project):
    _, (status, text) = pay_with(page, project)

    assert status == "success", f"The payment was not completed (status {status}), so the reload cannot be checked. {where(page)}"
    number = order_number(text)
    log = track(page)
    mark = len(log)
    try:
        page.reload(wait_until="domcontentloaded", timeout=100000)
    except Exception:
        pass
    settle(page)

    posts = [f"{method} {url}" for method, url in log[mark:] if method == "POST"]
    after = body_text(page)
    assert not posts, f"Reloading the confirmation page sent a new request: {posts[:3]}."
    assert not LEAK_TEXT.search(after), f"Reloading the confirmation page shows an error. {where(page)}"
    if number:
        again = order_number(after)
        assert again in (None, number), f"The order number changed after a reload ({number} -> {again})."