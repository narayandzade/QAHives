import json
import os
import re
import time
import warnings
from urllib.parse import urlparse

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import expect

try:
    from helpers import captcha
except ImportError:
    from tests.helpers import captcha

try:
    from dotenv import load_dotenv

    load_dotenv(override=True)
except ImportError:
    pass

NAV_TIMEOUT = 100000

SEEN_SCRIPT = r"""
(() => {
  if (window.__qaSeenReady) return;
  window.__qaSeenReady = true;
  window.__qaSeen = [];
  const visible = el => {
    if (!el || !el.getClientRects || el.getClientRects().length === 0) return false;
    const style = getComputedStyle(el);
    return style.visibility !== 'hidden' && style.display !== 'none';
  };
  const push = text => {
    const value = (text || '').replace(/\s+/g, ' ').trim();
    if (value && value.length < 500 && window.__qaSeen.length < 300) window.__qaSeen.push(value);
  };
  const scan = node => {
    if (node.nodeType === 3) {
      if (visible(node.parentElement)) push(node.textContent);
    } else if (node.nodeType === 1 && visible(node)) {
      push(node.innerText);
    }
  };
  new MutationObserver(records => {
    for (const record of records) {
      record.addedNodes.forEach(scan);
      if (record.type === 'characterData') scan(record.target);
    }
  }).observe(document, {childList: true, subtree: true, characterData: true});
})();
"""

CONSOLE_NOISE = re.compile(
    r"favicon|tawk\.to|hcaptcha|recaptcha|gstatic|googletagmanager|google-analytics|doubleclick|facebook|fbcdn|hotjar|clarity\.ms|cloudflareinsights",
    re.IGNORECASE,
)
AUTH_ERROR = re.compile(
    r"invalid|incorrect|wrong|do(es)? not match|doesn'?t match|credentials|failed|try again|unable|error",
    re.IGNORECASE,
)
LEAKY_ERROR = re.compile(
    r"no account|not registered|not found|does not exist|doesn'?t exist|unknown (user|email)|no user",
    re.IGNORECASE,
)
FIELD_ERROR = re.compile(
    r"required|invalid|valid email|must be|cannot be empty|can'?t be blank|please (fill|enter)|field is",
    re.IGNORECASE,
)
LOGOUT_NAME = re.compile(r"log\s*out|sign\s*out", re.IGNORECASE)
MENU_TOGGLES = (
    "[data-bs-toggle=dropdown], [data-toggle=dropdown], .dropdown-toggle, "
    "[aria-haspopup=true], .user-menu, .profile, .avatar"
)
MESSAGE_NODES = (
    ".alert, .alert-danger, .invalid-feedback, .text-danger, .error, .errors, .help-block, [role=alert], "
    ".swal2-popup, .swal2-container, .toast, .toast-message, .notification, .flash"
)
PROTECTED_KEYS = ("dashboard", "account", "profile", "orders")
OVERLAY_CLOSE = (
    "#onetrust-accept-btn-handler, .cc-allow, .cc-dismiss, .cc-btn, #cookie-accept, .cookie-accept, "
    "[id*=cookie] button, [class*=cookie] button, [id*=consent] button, [class*=consent] button, "
    ".modal.show [data-bs-dismiss=modal], .modal.show [data-dismiss=modal], .modal.show .btn-close, .modal.show .close, "
    ".swal2-confirm, .mfp-close, .fancybox-close-small, .popup-close, .newsletter-close, [aria-label=Close i]"
)

LOGIN_FORM = (
    "form:has(input[type=password]):not(:has(input[name*=confirm i])):not(:has(input[name*=password_confirmation i])) >> nth=0"
)
GENERIC = {
    "login_form": LOGIN_FORM,
    "login_email": (
        f"{LOGIN_FORM} >> :is(input[type=email], input[name*=email i], input[name*=user i], "
        "input[name*=login i], input[type=text]) >> nth=0"
    ),
    "login_password": f"{LOGIN_FORM} >> input[type=password] >> nth=0",
    "login_submit": (
        f"{LOGIN_FORM} >> :is(button[type=submit], input[type=submit], "
        "button:not([type=button]):not([type=reset])) >> nth=0"
    ),
}

DIALOGS: dict[int, list[str]] = {}
RESOLVED: dict[int, dict[str, str]] = {}


@pytest.fixture(autouse=True)
def qa_feedback_watch(page):
    messages: list[str] = []
    DIALOGS[id(page)] = messages
    RESOLVED[id(page)] = {}

    def on_dialog(dialog):
        messages.append(dialog.message)
        try:
            dialog.accept()
        except Exception:
            pass

    page.on("dialog", on_dialog)
    page.add_init_script(SEEN_SCRIPT)
    yield
    DIALOGS.pop(id(page), None)
    RESOLVED.pop(id(page), None)


def env_flag(name):
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def path_of(url):
    return urlparse(url).path.rstrip("/")


def unique_email(project, tag):
    prefix = getattr(project, "email_prefix", "qa") or "qa"
    domain = getattr(project, "email_domain", "example.com") or "example.com"
    return f"{prefix}+{tag}{int(time.time())}@{domain}"


def body_text(page):
    return " ".join(page.locator("body").inner_text().split())


def message_text(page):
    try:
        items = page.evaluate(
            """(selector) => Array.from(document.querySelectorAll(selector))
                .filter(el => el.offsetParent !== null || getComputedStyle(el).position === 'fixed')
                .map(el => (el.innerText || '').trim())
                .filter(Boolean)""",
            MESSAGE_NODES,
        )
    except Exception:
        return ""
    return " ".join(" ".join(items).split())


def full_text(page):
    parts = [body_text(page), message_text(page)]
    parts.extend(DIALOGS.get(id(page), []))
    try:
        parts.extend(page.evaluate("() => window.__qaSeen || []"))
    except Exception:
        pass
    return " ".join(parts)


def wait_for_feedback(page, pattern, seconds=6):
    deadline = time.time() + seconds
    while True:
        try:
            text = full_text(page)
        except Exception:
            text = ""
        if pattern.search(text) or time.time() >= deadline:
            return text
        page.wait_for_timeout(400)


def saved_selector(project, key):
    try:
        return project.sel(key) or None
    except Exception:
        return None


def resolve_selectors(page, project):
    chosen = RESOLVED.setdefault(id(page), {})
    wait = 8000
    for key in GENERIC:
        value = saved_selector(project, key)
        picked = None
        if value:
            try:
                page.wait_for_selector(value, state="attached", timeout=wait)
                picked = value
            except Exception:
                picked = None
            wait = 1500
        chosen[key] = picked or GENERIC[key]


def sel(page, project, key):
    return RESOLVED.get(id(page), {}).get(key) or saved_selector(project, key) or GENERIC[key]


def dismiss_overlays(page):
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
    items = page.locator(OVERLAY_CLOSE)
    try:
        total = min(items.count(), 6)
    except Exception:
        return
    for index in range(total):
        try:
            if items.nth(index).is_visible():
                items.nth(index).click(timeout=1500)
        except Exception:
            continue


def press(page, locator):
    target = locator.first
    try:
        if target.is_disabled(timeout=3000):
            return False
    except Exception:
        pass
    last = None
    for _ in range(3):
        try:
            target.scroll_into_view_if_needed(timeout=3000)
            target.click(timeout=4000)
            return True
        except Exception as error:
            last = error
            dismiss_overlays(page)
    try:
        target.click(timeout=3000, force=True)
        return True
    except Exception as error:
        last = error
    try:
        target.evaluate("el => el.click()", timeout=3000)
        return True
    except Exception as error:
        last = error
    try:
        target.evaluate("el => { const form = el.form || el.closest('form'); form.requestSubmit(); }", timeout=3000)
        return True
    except Exception as error:
        last = error
    raise AssertionError(
        "The element could not be clicked after dismissing overlays, forcing the click and a script click: "
        f"{str(last)[:200]}"
    )


def watch_console(page, project):
    errors: list[str] = []
    ignored = [str(item) for item in (getattr(project, "ignore_console", ()) or ())]
    site_host = urlparse(project.base_url).netloc.lower()

    def foreign(url):
        host = urlparse(url).netloc.lower()
        return bool(host) and host != site_host

    def keep(text):
        return not CONSOLE_NOISE.search(text) and not any(item in text for item in ignored)

    def on_console(message):
        if message.type != "error":
            return
        try:
            source = (message.location or {}).get("url", "")
        except Exception:
            source = ""
        text = message.text
        if text.startswith("Failed to load resource") and source:
            text = f"{text} ({source})"
        if keep(text) and not foreign(source):
            errors.append(text)

    def on_pageerror(error):
        text = str(error)
        stack = getattr(error, "stack", "") or ""
        urls = re.findall(r"https?://[^\s)\"']+", stack)
        if urls and all(foreign(url) for url in urls):
            return
        if keep(text):
            errors.append(text)

    page.on("console", on_console)
    page.on("pageerror", on_pageerror)
    return errors


def console_failure(label, errors):
    unique = list(dict.fromkeys(errors))
    return f"CONSOLE_ERRORS {json.dumps(unique, ensure_ascii=False)}\nConsole errors on {label}"


def console_gate(label, errors):
    if not errors:
        return
    if env_flag("QA_STRICT_CONSOLE"):
        pytest.fail(console_failure(label, errors), pytrace=False)
    warnings.warn(console_failure(label, errors))


def open_login(page, project, keys=False):
    if keys:
        captcha.prepare(page, project)
    response = page.goto(project.url("login"), wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    resolve_selectors(page, project)
    expect(page.locator(sel(page, project, "login_email"))).to_be_visible(timeout=NAV_TIMEOUT)
    return response


def fill_login(page, project, email, password, solve=True):
    open_login(page, project, keys=solve)
    page.fill(sel(page, project, "login_email"), email)
    page.fill(sel(page, project, "login_password"), password)
    if solve:
        captcha.solve(page)


def submit_login(page, project, wait=15000):
    button = page.locator(sel(page, project, "login_submit"))
    try:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=wait):
            press(page, button)
    except PlaywrightTimeout:
        pass
    page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)


def left_login(page, project):
    if project.paths["login"] not in page.url:
        return True
    try:
        return page.locator(sel(page, project, "login_password")).count() == 0
    except Exception:
        return False


def attempt_login(page, project, email, password, settle=4):
    fill_login(page, project, email, password)
    submit_login(page, project, wait=10000)
    deadline = time.time() + settle
    while True:
        if left_login(page, project):
            return True
        if time.time() >= deadline:
            return False
        page.wait_for_timeout(400)


def login_with_fallback(page, project, credentials):
    for password in credentials.candidates:
        if attempt_login(page, project, credentials.email, password):
            credentials.password = password
            return True
    return False


def assert_still_on_login(page, project):
    assert project.paths["login"] in page.url, (
        f"The browser left the login page and is now on {page.url}, but it should have stayed on the login form."
    )
    expect(page.locator(sel(page, project, "login_form"))).to_be_visible(timeout=NAV_TIMEOUT)
    expect(page.locator(sel(page, project, "login_email"))).to_be_visible(timeout=NAV_TIMEOUT)


def invalid_field_count(page):
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('input:invalid, select:invalid, textarea:invalid'))"
        ".filter(el => el.offsetParent !== null).length"
    )


def find_logout(page):
    candidates = "a, button, [role=menuitem], input[type=submit], input[type=button]"

    def search():
        matches = page.locator(candidates).filter(has_text=LOGOUT_NAME)
        matches = matches.or_(page.locator("input[value*=logout i], input[value*='log out' i], [href*=logout i]"))
        hidden = None
        for index in range(min(matches.count(), 10)):
            item = matches.nth(index)
            if item.is_visible():
                return item, True
            hidden = hidden or item
        return hidden, False

    item, visible = search()
    if visible:
        return item
    toggles = page.locator(MENU_TOGGLES)
    for index in range(min(toggles.count(), 5)):
        try:
            if toggles.nth(index).is_visible():
                toggles.nth(index).click(timeout=2000)
        except Exception:
            continue
        item, visible = search()
        if visible:
            return item
    return item


def assert_no_session(page, project, when):
    assert find_logout(page) is None, f"A logout control is shown {when}, so a session may have been created."
    for key in PROTECTED_KEYS:
        if key in project.paths:
            page.goto(project.url(key), wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
            assert project.paths["login"] in page.url or page.locator(sel(page, project, "login_form")).count() > 0, (
                f"The protected page '{key}' is reachable {when}: the browser is on {page.url} "
                "and no login form is shown."
            )


def note_missing_message(what, text):
    if env_flag("QA_REQUIRE_ERROR_MESSAGE"):
        pytest.fail(f"No error message was shown {what}. Page text: {text[:400]}", pytrace=False)
    warnings.warn(f"Login was rejected {what} but the page showed no visible error message.")


@pytest.mark.tid(
    "LOG-01",
    title="Open login page",
    expected="Form loads, no console errors, HTTP 200",
    priority="P0",
    prod=True,
)
def test_login_page_loads(page, project):
    project.require("login")
    console_errors = watch_console(page, project)

    response = open_login(page, project)
    page.wait_for_load_state("load", timeout=NAV_TIMEOUT)

    assert response is not None, f"The login page {project.url('login')} did not respond."
    assert response.status == 200, f"The login page returned HTTP {response.status} instead of 200."
    expect(page.locator(sel(page, project, "login_form"))).to_be_visible()
    expect(page.locator(sel(page, project, "login_email"))).to_be_visible()
    expect(page.locator(sel(page, project, "login_password"))).to_be_visible()
    expect(page.locator(sel(page, project, "login_submit"))).to_be_visible()
    expect(page.locator(sel(page, project, "login_submit"))).to_be_enabled()
    console_gate("login page", console_errors)


@pytest.mark.tid(
    "LOG-02",
    title="Valid login",
    expected="Leaves the login page, no login form shown",
    priority="P0",
    live="login",
)
def test_login_valid_user(page, project, credentials):
    project.require("login")

    logged_in = login_with_fallback(page, project, credentials)

    assert logged_in, (
        f"Login did not leave the login page with any of the {len(credentials.candidates)} configured passwords "
        f"for {credentials.email}. The browser is on {page.url}. Page text: {full_text(page)[:400]}"
    )
    expect(page.locator(sel(page, project, "login_form"))).to_have_count(0, timeout=NAV_TIMEOUT)
    expect(page.locator(sel(page, project, "login_password"))).to_have_count(0, timeout=NAV_TIMEOUT)


@pytest.mark.tid(
    "LOG-03",
    title="Wrong password",
    expected="Rejected, no session created",
    priority="P0",
    prod=True,
    live="login",
)
def test_login_wrong_password(page, project, credentials):
    project.require("login")

    fill_login(page, project, credentials.email, f"{credentials.password}-wrong")
    submit_login(page, project)

    assert_still_on_login(page, project)
    text = wait_for_feedback(page, AUTH_ERROR)
    if not AUTH_ERROR.search(text):
        note_missing_message("after a wrong password", text)
    assert_no_session(page, project, "after a wrong password")


@pytest.mark.tid(
    "LOG-04",
    title="Unknown email",
    expected="Rejected, same generic error, no user enumeration",
    priority="P1",
    prod=True,
    live="login",
)
def test_login_unknown_email(page, project, credentials):
    project.require("login")

    fill_login(page, project, unique_email(project, "nouser"), credentials.password)
    submit_login(page, project)

    assert_still_on_login(page, project)
    text = wait_for_feedback(page, AUTH_ERROR)
    if not AUTH_ERROR.search(text):
        note_missing_message("for an unknown email", text)
    leak = LEAKY_ERROR.search(text)
    assert not leak, (
        f"The error is not generic: it reveals that the account does not exist ('{leak.group(0)}'), "
        "which lets an attacker find out which emails are registered."
    )
    assert_no_session(page, project, "after an unknown email")


@pytest.mark.tid(
    "LOG-05",
    title="Empty or invalid fields",
    expected="Field-level validation shown, no session created",
    priority="P1",
    prod=True,
)
def test_login_empty_or_invalid_fields(page, project):
    project.require("login")

    open_login(page, project)
    press(page, page.locator(sel(page, project, "login_submit")))
    page.wait_for_timeout(1500)
    assert_still_on_login(page, project)
    text = full_text(page)
    assert invalid_field_count(page) > 0 or FIELD_ERROR.search(text), (
        f"Submitting the empty login form showed no field-level validation message. Page text: {text[:400]}"
    )

    open_login(page, project)
    page.fill(sel(page, project, "login_email"), "not-an-email")
    page.fill(sel(page, project, "login_password"), "x")
    press(page, page.locator(sel(page, project, "login_submit")))
    page.wait_for_timeout(1500)
    assert_still_on_login(page, project)
    text = full_text(page)
    assert invalid_field_count(page) > 0 or FIELD_ERROR.search(text) or AUTH_ERROR.search(text), (
        f"The malformed email 'not-an-email' was not rejected with any message. Page text: {text[:400]}"
    )
    assert find_logout(page) is None, "A logout control is shown after invalid fields, so a session may have been created."


@pytest.mark.tid(
    "LOG-06",
    title="Captcha on login",
    expected="Login blocked without solving the captcha",
    priority="P1",
    captcha=True,
    prod=True,
)
def test_login_captcha_enforced(page, project, credentials):
    project.require("login")

    open_login(page, project)
    if not captcha.present(page, wait=10000):
        pytest.skip("Captcha is not enabled on the login page")

    page.fill(sel(page, project, "login_email"), credentials.email)
    page.fill(sel(page, project, "login_password"), credentials.password)
    submit_login(page, project, wait=8000)

    assert_still_on_login(page, project)
    expect(page.locator(sel(page, project, "login_password"))).to_be_visible()
    assert find_logout(page) is None, "Login succeeded without solving the captcha: a logout control is shown."


@pytest.mark.tid(
    "LOG-07",
    title="Logout",
    expected="Session ended, protected pages redirect to login",
    priority="P0",
    live="login",
)
def test_logout(page, project, credentials):
    project.require("login")

    assert login_with_fallback(page, project, credentials), (
        f"Login did not succeed for {credentials.email}, so logout could not be tested. "
        f"The browser is on {page.url}. Page text: {full_text(page)[:400]}"
    )

    logout = find_logout(page)
    assert logout is not None, f"No logout control was found after logging in. The browser is on {page.url}."
    press(page, logout)
    page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)

    open_login(page, project)
    expect(page.locator(sel(page, project, "login_form"))).to_be_visible(timeout=NAV_TIMEOUT)

    for key in PROTECTED_KEYS:
        if key in project.paths:
            page.goto(project.url(key), wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
            assert project.paths["login"] in page.url or page.locator(sel(page, project, "login_form")).count() > 0, (
                f"The protected page '{key}' is still reachable after logout: the browser is on {page.url} "
                "and no login form is shown."
            )