import json
import os
import re
import time
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import expect

try:
    from helpers.mailbox import first_link, new_password, temp_email, wait_for_email
except ImportError:
    from tests.helpers.mailbox import first_link, new_password, temp_email, wait_for_email

try:
    from dotenv import load_dotenv

    load_dotenv(override=True)
except ImportError:
    pass

WAIT_FOR_CAPTCHA = False

NAV_TIMEOUT = 100000
SUBMIT_NAME = re.compile(r"^\s*(sign\s*up|register|create\s+account|join)\s*$", re.IGNORECASE)
TAB_NAME = re.compile(r"^\s*(sign\s*up|register|create\s+account)\s*$", re.IGNORECASE)
ERROR_TEXT = re.compile(
    r"oops|error occurred|method not allowed|whoops|server error|something went wrong"
    r"|already (been )?(taken|registered)|already exists|email has already",
    re.IGNORECASE,
)
SUCCESS_TEXT = re.compile(
    r"success|verify|verification|check your email|thank|welcome|registered|confirm|activate",
    re.IGNORECASE,
)
ACCEPTED_TEXT = re.compile(
    r"registered successfully|verify your email|check your email|account (has been )?created|thank you for (registering|signing)",
    re.IGNORECASE,
)
DUPLICATE_TEXT = re.compile(
    r"already (been )?(taken|registered|in use)|already exists|email has already|exists",
    re.IGNORECASE,
)
VALIDATION_TEXT = re.compile(
    r"required|invalid|valid email|must be|must match|do(es)? not match|at least|too short|too weak"
    r"|cannot be empty|can'?t be blank|please (fill|enter)|field is|confirmation|format",
    re.IGNORECASE,
)
FEEDBACK_TEXT = re.compile(VALIDATION_TEXT.pattern + "|" + ERROR_TEXT.pattern, re.IGNORECASE)
DUPLICATE_OR_ERROR = re.compile(DUPLICATE_TEXT.pattern + "|" + ERROR_TEXT.pattern, re.IGNORECASE)
CAPTCHA_ERROR_TEXT = re.compile(
    r"invalid (site|domain|key)|site key|sitekey|error for site owner|key.*(invalid|missing)|invalid.*key",
    re.IGNORECASE,
)
CONSOLE_NOISE = re.compile(
    r"favicon|tawk\.to|hcaptcha|recaptcha|gstatic|googletagmanager|google-analytics|doubleclick|facebook|fbcdn|hotjar|clarity\.ms|cloudflareinsights",
    re.IGNORECASE,
)
SITEKEY_FORMAT = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$|^6L[\w-]{38}$", re.IGNORECASE)
SITEKEY_ATTR = re.compile(r"""(data-sitekey\s*=\s*)(["'])[^"']+\2""", re.IGNORECASE)
SITEKEY_JS = re.compile(r"""(sitekey["']?\s*[:=]\s*)(["'])[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\2""", re.IGNORECASE)
SITEKEY_QUERY = re.compile(r"(sitekey=)[0-9a-f\-]{36}", re.IGNORECASE)
CAPTCHA_FRAME = "iframe[src*='hcaptcha'], iframe[src*='recaptcha'], iframe[title*='captcha' i]"
CAPTCHA_WIDGET = "[data-sitekey], .h-captcha, .g-recaptcha, " + CAPTCHA_FRAME
CAPTCHA_SOLVED_JS = """
() => {
    const fields = document.querySelectorAll(
        "textarea[name='h-captcha-response'], textarea[name='g-recaptcha-response'], input[name='h-captcha-response']"
    );
    for (const field of fields) {
        if (field.value && field.value.length > 20) return true;
    }
    const frames = document.querySelectorAll("iframe[data-hcaptcha-response]");
    for (const frame of frames) {
        const value = frame.getAttribute("data-hcaptcha-response");
        if (value && value.length > 20) return true;
    }
    return false;
}
"""
STRONG_PASSWORD = "Valid#Pass12345"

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
OVERLAY_CLOSE = (
    "#onetrust-accept-btn-handler, .cc-allow, .cc-dismiss, .cc-btn, #cookie-accept, .cookie-accept, "
    "[id*=cookie] button, [class*=cookie] button, [id*=consent] button, [class*=consent] button, "
    ".modal.show [data-bs-dismiss=modal], .modal.show [data-dismiss=modal], .modal.show .btn-close, .modal.show .close, "
    ".swal2-confirm, .mfp-close, .fancybox-close-small, .popup-close, .newsletter-close, [aria-label=Close i]"
)

DIALOGS: dict[int, list[str]] = {}


@pytest.fixture(autouse=True)
def qa_feedback_watch(page):
    messages: list[str] = []
    DIALOGS[id(page)] = messages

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


def path_of(url):
    return urlparse(url).path.rstrip("/")


def test_mode_enabled():
    return os.getenv("QA_HCAPTCHA_TEST_MODE", "").strip().lower() in ("1", "true", "yes", "on")


def hcaptcha_test_sitekey():
    value = os.getenv("HCAPTCHA_TEST_SITEKEY", "").strip()
    if not value:
        pytest.fail("HCAPTCHA_TEST_SITEKEY is empty. Set HCAPTCHA_TEST_SITEKEY in .env when QA_HCAPTCHA_TEST_MODE=1.")
    return value


def env_flag(name):
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def listed(items):
    return ", ".join(items) if items else "none"


def unique_email(project, tag):
    prefix = getattr(project, "email_prefix", "qa") or "qa"
    domain = getattr(project, "email_domain", "example.com") or "example.com"
    return temp_email(prefix=f"{prefix}{tag}", domain=domain)


def enable_hcaptcha_test_key(page, project):
    sitekey = hcaptcha_test_sitekey()
    site_host = urlparse(project.base_url).netloc.lower()
    register_path = path_of(project.url("register"))

    def rewrite_document(route):
        response = route.fetch()
        if "text/html" not in response.headers.get("content-type", ""):
            route.fulfill(response=response)
            return
        body = response.text()
        body = SITEKEY_ATTR.sub(rf"\g<1>\g<2>{sitekey}\g<2>", body)
        body = SITEKEY_JS.sub(rf"\g<1>\g<2>{sitekey}\g<2>", body)
        body = SITEKEY_QUERY.sub(rf"\g<1>{sitekey}", body)
        route.fulfill(response=response, body=body)

    def rewrite_hcaptcha(route):
        url = SITEKEY_QUERY.sub(rf"\g<1>{sitekey}", route.request.url)
        route.continue_(url=url)

    def is_register_document(url):
        parsed = urlparse(url)
        return parsed.netloc.lower() == site_host and path_of(url) == register_path

    page.route(is_register_document, rewrite_document)
    page.route(re.compile(r"https://[^/]*hcaptcha\.com/.*"), rewrite_hcaptcha)


def saved_selector(project, key):
    try:
        value = project.sel(key)
    except Exception:
        return None
    return value or None


def saved_locator(page, project, key):
    selector = saved_selector(project, key)
    if not selector:
        return None
    candidate = page.locator(selector)
    return candidate if candidate.count() > 0 else None


def register_fields(page, project):
    form = saved_locator(page, project, "register_form")
    scope = form.first if form is not None else page

    name = saved_locator(page, project, "register_name")
    email = saved_locator(page, project, "register_email")
    submit = saved_locator(page, project, "register_submit")

    if name is None:
        name = scope.locator("input[name*=name i], input[placeholder*=name i]")
    if email is None:
        email = scope.locator("input[type=email], input[name*=email i], input[placeholder*=email i]")
    if submit is None:
        if form is not None:
            submit = scope.locator("button[type=submit], input[type=submit]")
        else:
            submit = page.get_by_role("button", name=SUBMIT_NAME).or_(
                page.locator("button[type=submit], input[type=submit]")
            )

    passwords = scope.locator("input[type=password]")
    if passwords.count() == 0:
        saved_password = saved_locator(page, project, "register_password")
        passwords = saved_password if saved_password is not None else passwords

    return {
        "form": form.first if form is not None else None,
        "name": name.first,
        "email": email.first,
        "passwords": passwords,
        "submit": submit.first,
    }


def on_register_form(page, project):
    try:
        fields = register_fields(page, project)
        return fields["email"].is_visible() and fields["passwords"].count() > 0
    except Exception:
        return False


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


def open_register_form(page, project):
    page.wait_for_selector("input", state="attached", timeout=NAV_TIMEOUT)
    fields = register_fields(page, project)
    if fields["email"].is_visible():
        return fields
    toggle = page.locator("a, button, [role=tab], li, span, label").filter(has_text=TAB_NAME).first
    try:
        toggle.click(timeout=5000)
    except Exception:
        pass
    fields = register_fields(page, project)
    expect(fields["email"]).to_be_visible(timeout=NAV_TIMEOUT)
    return fields


def load_register_page(page, project):
    response = page.goto(project.url("register"), wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    assert response is not None, f"The register page {project.url('register')} did not respond."
    assert response.status == 200, f"The register page returned HTTP {response.status} instead of 200."
    return open_register_form(page, project)


def fill_register(page, fields, email, password, first_name="Micky MouseDev", confirm=None):
    if fields["name"].count() > 0 and fields["name"].is_visible():
        fields["name"].fill(first_name)
    if email is not None:
        fields["email"].fill(email)
    for index in range(fields["passwords"].count()):
        value = password if index == 0 or confirm is None else confirm
        fields["passwords"].nth(index).fill(value)


def accept_terms(page, fields):
    boxes = page.locator("input[type=checkbox]")
    for index in range(boxes.count()):
        box = boxes.nth(index)
        if not box.is_visible() and not box.is_enabled():
            continue
        try:
            box.check(timeout=3000)
        except Exception:
            try:
                if not box.is_checked():
                    box.evaluate("el => el.click()")
            except Exception:
                pass


def body_text(page):
    return " ".join(page.locator("body").inner_text().split())


def full_text(page):
    parts = [body_text(page)]
    parts.extend(DIALOGS.get(id(page), []))
    try:
        parts.extend(page.evaluate("() => window.__qaSeen || []"))
    except Exception:
        pass
    return " ".join(parts)


def wait_for_feedback(page, pattern, seconds=4):
    deadline = time.time() + seconds
    while True:
        try:
            text = full_text(page)
        except Exception:
            text = ""
        if pattern.search(text) or time.time() >= deadline:
            return text
        page.wait_for_timeout(400)


def invalid_field_count(page):
    return page.evaluate(
        "() => Array.from(document.querySelectorAll('input:invalid, select:invalid, textarea:invalid'))"
        ".filter(el => el.offsetParent !== null).length"
    )


def track_requests(page, project):
    site_host = urlparse(project.base_url).netloc.lower()
    failed: list[str] = []
    posted: list[str] = []

    def record_request(request):
        if request.method != "GET" and urlparse(request.url).netloc.lower() == site_host:
            posted.append(f"{request.method} {request.url}")

    def record_response(response):
        request = response.request
        if urlparse(response.url).netloc.lower() != site_host:
            return
        if response.status >= 400 and (request.is_navigation_request() or request.method != "GET"):
            failed.append(f"{request.method} {response.status} {response.url}")

    page.on("request", record_request)
    page.on("response", record_response)
    return posted, failed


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


def captcha_present(page, wait=8000):
    try:
        page.wait_for_selector(CAPTCHA_WIDGET, state="attached", timeout=wait)
        return True
    except PlaywrightTimeout:
        return False


def click_submit(page, fields, wait=2500):
    press(page, fields["submit"])
    page.wait_for_timeout(wait)
    page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)


def left_register(page, project, start_path):
    return path_of(page.url) != start_path and not on_register_form(page, project)


def assert_rejected(page, project, start_path, what, need_message=True):
    assert not left_register(page, project, start_path), (
        f"{what} was not rejected: the browser left the register form and landed on {page.url}. "
        f"Page text: {body_text(page)[:400]}"
    )
    if need_message:
        invalid = invalid_field_count(page)
        text = full_text(page) if invalid > 0 else wait_for_feedback(page, FEEDBACK_TEXT, 3)
        shown = invalid > 0 or FEEDBACK_TEXT.search(text)
        assert shown, f"{what} was not rejected with a validation message. Page text: {text[:400]}"


def solve_captcha(page, seconds):
    if not WAIT_FOR_CAPTCHA:
        return

    if page.locator(CAPTCHA_FRAME).count() == 0:
        return

    if test_mode_enabled():
        try:
            checkbox = page.frame_locator("iframe[src*='hcaptcha.com'][src*='checkbox']").first.locator("#checkbox")
            checkbox.click(timeout=20000)
            page.wait_for_function(CAPTCHA_SOLVED_JS, timeout=20000)
        except PlaywrightTimeout:
            pytest.fail(
                "The hCaptcha test key was not accepted by the widget. "
                "Check that QA_HCAPTCHA_TEST_MODE=1 and that the page renders the hCaptcha checkbox."
            )
        return

    print(f"\n>>> SOLVE THE CAPTCHA in the browser window now. Waiting up to {seconds}s...", flush=True)
    try:
        page.wait_for_function(CAPTCHA_SOLVED_JS, timeout=seconds * 1000)
    except PlaywrightTimeout:
        pytest.fail(f"The captcha was not solved within {seconds} seconds. The browser is still on {page.url}.")
    print(">>> Captcha solved, continuing.", flush=True)


@pytest.mark.tid(
    "REG-01",
    title="Open register page",
    expected="Form loads, no console errors, HTTP 200",
    priority="P0",
    prod=True,
)
def test_register_page_loads(page, project):
    project.require("register")
    console_errors = watch_console(page, project)

    fields = load_register_page(page, project)
    page.wait_for_load_state("load", timeout=NAV_TIMEOUT)

    expect(fields["email"]).to_be_visible()
    expect(fields["passwords"].first).to_be_visible()
    expect(fields["submit"]).to_be_visible()
    expect(fields["submit"]).to_be_enabled()
    assert fields["passwords"].count() >= 1, "The register form has no password field."
    assert not console_errors, console_failure("register page", console_errors)


@pytest.mark.tid(
    "REG-02",
    title="Empty required fields",
    expected="Field-level validation shown, nothing accepted",
    priority="P0",
    prod=True,
)
def test_register_empty_required_fields(page, project):
    project.require("register")
    posted, _ = track_requests(page, project)

    fields = load_register_page(page, project)
    start_path = path_of(page.url)
    click_submit(page, fields)

    assert_rejected(page, project, start_path, "The empty form")
    text = full_text(page)
    assert not ACCEPTED_TEXT.search(text) or invalid_field_count(page) > 0 or VALIDATION_TEXT.search(text), (
        f"The empty form looks accepted: a success message is shown and no validation appeared. "
        f"Requests sent to the site: {listed(posted)}."
    )


@pytest.mark.tid(
    "REG-03",
    title="Invalid email format",
    expected="Rejected with an email message",
    priority="P1",
    prod=True,
)
def test_register_invalid_email_format(page, project):
    project.require("register")

    fields = load_register_page(page, project)
    start_path = path_of(page.url)
    fill_register(page, fields, "not-an-email", STRONG_PASSWORD)
    accept_terms(page, fields)
    click_submit(page, fields)

    assert_rejected(page, project, start_path, "The invalid email 'not-an-email'")
    email_invalid = fields["email"].evaluate("el => !el.checkValidity()") if fields["email"].count() else False
    text = full_text(page)
    assert email_invalid or re.search(r"valid email|email.*(invalid|valid)|invalid.*email|format", text, re.IGNORECASE), (
        f"The invalid email 'not-an-email' was not rejected with an email message. Page text: {text[:400]}"
    )


@pytest.mark.tid(
    "REG-04",
    title="Weak or mismatched password",
    expected="Rejected with a validation message",
    priority="P1",
    prod=True,
)
def test_register_weak_or_mismatched_password(page, project):
    project.require("register")
    address = unique_email(project, "weakpw")

    fields = load_register_page(page, project)
    start_path = path_of(page.url)
    if fields["passwords"].count() >= 2:
        fill_register(page, fields, address, STRONG_PASSWORD, confirm="Different#Pass999")
    else:
        fill_register(page, fields, address, "1")
    accept_terms(page, fields)
    click_submit(page, fields)

    assert_rejected(page, project, start_path, "The weak or mismatched password")


@pytest.mark.tid(
    "REG-05",
    title="Register with existing email",
    expected="Clear error, no duplicate account",
    priority="P0",
    live="register",
)
def test_register_existing_email(page, project, credentials):
    project.require("register")
    posted, _ = track_requests(page, project)

    fields = load_register_page(page, project)
    start_path = path_of(page.url)
    captcha_blocks = captcha_present(page, wait=3000) and not WAIT_FOR_CAPTCHA

    fill_register(page, fields, credentials.email, credentials.password)
    accept_terms(page, fields)
    solve_captcha(page, int(os.getenv("QA_CAPTCHA_TIMEOUT", "180") or "180"))
    click_submit(page, fields)

    assert not left_register(page, project, start_path), (
        f"Registering with the existing email {credentials.email} moved the browser to {page.url} "
        f"instead of staying on the register form. Requests sent to the site: {listed(posted)}."
    )
    if captcha_blocks:
        text = full_text(page)
        assert not ACCEPTED_TEXT.search(text), (
            f"The existing email {credentials.email} appears to have been accepted. Page text: {text[:400]}"
        )
        return
    text = wait_for_feedback(page, DUPLICATE_OR_ERROR)
    assert DUPLICATE_OR_ERROR.search(text), (
        f"No clear 'already registered' error was shown for the existing email {credentials.email}. Page text: {text[:400]}"
    )


@pytest.mark.tid(
    "REG-06",
    title="Captcha keys configured",
    expected="Widget present, site key valid, no key or domain error",
    priority="P1",
    captcha=True,
    prod=True,
)
def test_register_captcha_keys_configured(page, project):
    project.require("register")

    load_register_page(page, project)
    assert captcha_present(page, wait=15000), "No captcha widget was found on the register page."

    sitekeys = page.evaluate(
        """() => Array.from(document.querySelectorAll('[data-sitekey]'))
                      .map(el => el.getAttribute('data-sitekey'))"""
    )
    frame_keys = page.evaluate(
        """() => Array.from(document.querySelectorAll("iframe[src*='hcaptcha'], iframe[src*='recaptcha']"))
                      .map(el => el.src)"""
    )
    assert sitekeys or frame_keys, "The captcha markup on the register page has no site key."
    for key in sitekeys:
        assert key and key.strip(), "The captcha widget has an empty data-sitekey."
        assert SITEKEY_FORMAT.match(key.strip()), f"The captcha site key '{key}' has an unexpected format."

    page.wait_for_selector(CAPTCHA_FRAME, state="attached", timeout=20000)
    page.wait_for_timeout(2000)
    text = body_text(page)
    error = CAPTCHA_ERROR_TEXT.search(text)
    assert not error, f"The captcha shows a key or domain error: '{error.group(0)}'."


@pytest.mark.tid(
    "REG-07",
    title="Captcha missing",
    expected="Submission blocked, no account created",
    priority="P0",
    captcha=True,
)
def test_register_missing_captcha(page, project, credentials):
    project.require("register")
    posted, _ = track_requests(page, project)

    fields = load_register_page(page, project)
    start_path = path_of(page.url)
    if not captcha_present(page, wait=8000):
        pytest.skip("No captcha on the register page; skipped to avoid creating a real account")

    fill_register(page, fields, unique_email(project, "nocaptcha"), credentials.password)
    accept_terms(page, fields)
    click_submit(page, fields, wait=4000)

    text = full_text(page)
    assert not ACCEPTED_TEXT.search(text), (
        f"Registration appears accepted without solving the captcha. Page text: {text[:400]}"
    )
    assert not left_register(page, project, start_path), (
        f"The form was submitted without solving the captcha and the browser moved to {page.url}, "
        f"where the register form is no longer shown. Requests sent to the site: {listed(posted)}."
    )


def register_account(page, project, address, password, first_name="Micky MouseDev", skip_on_captcha=True):
    posted, failed = track_requests(page, project)
    captcha_seconds = int(os.getenv("QA_CAPTCHA_TIMEOUT", "180") or "180")

    if WAIT_FOR_CAPTCHA and test_mode_enabled():
        enable_hcaptcha_test_key(page, project)

    fields = load_register_page(page, project)
    start_path = path_of(page.url)
    if skip_on_captcha and captcha_present(page, wait=1500) and not WAIT_FOR_CAPTCHA:
        pytest.skip("Captcha is enabled on the register page: set WAIT_FOR_CAPTCHA = True (and QA_HCAPTCHA_TEST_MODE=1, or solve it manually)")

    fill_register(page, fields, address, password, first_name=first_name)
    accept_terms(page, fields)

    solve_captcha(page, captcha_seconds)

    if path_of(page.url) == start_path and not posted:
        press(page, fields["submit"])

    try:
        page.wait_for_url(lambda current: path_of(current) != start_path, timeout=20000)
    except PlaywrightTimeout:
        pass

    page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)
    text = body_text(page)

    assert not failed, (
        f"The server returned an error after registering {address}: {listed(failed)}. "
        f"The form was on {start_path}. Requests sent to the site: {listed(posted)}."
    )

    error = ERROR_TEXT.search(text)
    assert not error, (
        f"An error message was shown after registering {address}: '{error.group(0)}'. "
        f"Requests sent to the site: {listed(posted)}. Page text: {text[:500]}"
    )

    left = path_of(page.url) != start_path
    assert left or SUCCESS_TEXT.search(full_text(page)), (
        f"The registration of {address} was not confirmed: no redirect and no success message. "
        f"The browser is still on {page.url}. Requests sent to the site: {listed(posted)}. Page text: {text[:500]}"
    )
    return text


def verification_mail(address, seconds=30):
    try:
        return wait_for_email(address, timeout=seconds)
    except TimeoutError:
        pytest.fail(f"No verification mail reached {address} within {seconds} seconds.")


def try_login(page, project, address, password):
    page.goto(project.url("login"), wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    page.fill(project.sel("login_email"), address)
    page.fill(project.sel("login_password"), password)
    press(page, page.locator(project.sel("login_submit")))
    page.wait_for_timeout(3000)
    page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)
    logged_in = page.locator(project.sel("login_form")).count() == 0 and project.paths["login"] not in page.url
    return logged_in, body_text(page)


@pytest.mark.tid(
    "REG-08",
    title="Register with valid unique data",
    expected="Account created, success message or redirect",
    priority="P0",
    live="register",
)
def test_register_new_user(page, project, credentials):
    project.require("register")

    address = os.getenv("QA_TEST_EMAIL", "").strip()
    assert address, "QA_TEST_EMAIL is empty. Paste a fresh Temp Mail address into .env before running."

    first_name = os.getenv("QA_FIRST_NAME", "Micky MouseDev").strip() or "Micky MouseDev"
    register_account(page, project, address, credentials.password, first_name=first_name, skip_on_captcha=False)


@pytest.mark.tid(
    "REG-09",
    title="Verification mail arrives",
    expected="Mail in inbox within 30 s with a link to the site and the brand name",
    priority="P0",
    feature="verify",
    live="register",
)
def test_verification_email_received(page, project):
    project.require("register")
    address = temp_email(prefix="qaverify", domain=getattr(project, "email_domain", "example.com") or "example.com")

    register_account(page, project, address, new_password())
    body = verification_mail(address)

    link = first_link(body)
    site_host = urlparse(project.base_url).netloc.lower()
    assert urlparse(link).netloc.lower() == site_host, (
        f"The verification link points to {urlparse(link).netloc} instead of the site {site_host}."
    )
    visible = re.sub(r"https?://\S+", " ", body)
    brand = re.sub(r"\W+", "", str(getattr(project, "name", "") or project.slug)).lower()
    assert brand in re.sub(r"\W+", "", visible).lower(), f"The brand name '{brand}' was not found in the verification mail."


@pytest.mark.tid(
    "REG-10",
    title="Open verification link",
    expected="Account marked verified, login allowed",
    priority="P0",
    feature="verify",
    live="register",
)
def test_verify_account_with_email_link(page, project):
    project.require("register")
    project.require("login")
    address = temp_email(prefix="qaverified", domain=getattr(project, "email_domain", "example.com") or "example.com")
    password = new_password()

    register_account(page, project, address, password)
    link = first_link(verification_mail(address))

    response = page.goto(link, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    assert response is not None and response.status < 400, (
        f"The verification link {link} returned HTTP {response.status if response else 'no response'}."
    )
    text = body_text(page)
    assert not ERROR_TEXT.search(text), f"An error was shown on the verification link page. Page text: {text[:400]}"

    logged_in, login_text = try_login(page, project, address, password)
    assert logged_in, (
        f"Login was not allowed after opening the verification link. The browser is on {page.url}. "
        f"Page text: {login_text[:400]}"
    )


@pytest.mark.tid(
    "REG-11",
    title="Login before verifying",
    expected="Blocked with a verify message",
    priority="P0",
    feature="verify",
    live="register",
)
def test_login_before_verification(page, project):
    project.require("register")
    project.require("login")
    if not env_flag("QA_REQUIRES_VERIFICATION"):
        pytest.skip("Set QA_REQUIRES_VERIFICATION=1 if the site blocks login until the email is verified")
    address = temp_email(prefix="qaunverified", domain=getattr(project, "email_domain", "example.com") or "example.com")
    password = new_password()

    register_account(page, project, address, password)
    logged_in, text = try_login(page, project, address, password)

    assert not logged_in, f"An unverified account could log in: the browser is on {page.url} and no login form is shown."
    assert re.search(r"verify|verification|confirm|activate", full_text(page), re.IGNORECASE), (
        f"Login was blocked but no message asked the user to verify the email. Page text: {text[:400]}"
    )


@pytest.mark.tid(
    "REG-12",
    title="Reused or tampered verification link",
    expected="Reused link handled gracefully, tampered link rejected",
    priority="P1",
    feature="verify",
    live="register",
)
def test_reused_or_invalid_verification_link(page, project):
    project.require("register")
    address = temp_email(prefix="qareuse", domain=getattr(project, "email_domain", "example.com") or "example.com")

    register_account(page, project, address, new_password())
    link = first_link(verification_mail(address))

    first = page.goto(link, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    assert first is not None and first.status < 400, (
        f"The verification link {link} returned HTTP {first.status if first else 'no response'}."
    )

    again = page.goto(link, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    again_text = body_text(page)
    assert again is not None and again.status < 500, (
        f"Opening the verification link a second time caused a server error (HTTP {again.status if again else 'no response'})."
    )
    assert not re.search(r"whoops|server error|stack trace|exception", again_text, re.IGNORECASE), (
        f"Opening the verification link a second time shows an error page. Page text: {again_text[:400]}"
    )

    parsed = urlparse(link)
    query = dict(parse_qsl(parsed.query))
    if "signature" in query:
        query["signature"] = query["signature"][::-1]
        tampered = urlunparse(parsed._replace(query=urlencode(query)))
    else:
        segments = parsed.path.split("/")
        segments[-1] = segments[-1][::-1] or "invalid"
        tampered = urlunparse(parsed._replace(path="/".join(segments)))

    response = page.goto(tampered, wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    text = body_text(page)
    rejected = (response is not None and response.status >= 400) or re.search(
        r"invalid|expired|not valid|forbidden|unauthori[sz]ed|403|404|already", text, re.IGNORECASE
    )
    assert rejected, f"The tampered verification link was accepted: {tampered}. Page text: {text[:400]}"
    assert not re.search(r"verified successfully|account (has been )?verified", text, re.IGNORECASE), (
        f"The account was verified with a tampered link. Page text: {text[:400]}"
    )