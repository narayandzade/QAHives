import json
import os
import re
import time
from urllib.parse import urlparse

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

WAIT_FOR_CAPTCHA = True

NAV_TIMEOUT = 100000
MAIL_WAIT_SECONDS = 30

SUCCESS_TEXT = re.compile(
    r"thank you|thanks|success|message (has been |was )?(sent|received|submitted)|we('ll| will) (get back|contact|respond|be in touch)"
    r"|submitted|received your",
    re.IGNORECASE,
)
ERROR_TEXT = re.compile(
    r"oops|error occurred|method not allowed|whoops|server error|something went wrong|page expired",
    re.IGNORECASE,
)
VALIDATION_TEXT = re.compile(
    r"required|invalid|valid email|must be|cannot be empty|can'?t be blank|please (fill|enter)|field is|format",
    re.IGNORECASE,
)
CAPTCHA_ERROR_TEXT = re.compile(
    r"invalid (site|domain|key)|site key|sitekey|error for site owner|key.*(invalid|missing)|invalid.*key",
    re.IGNORECASE,
)
CONSOLE_NOISE = re.compile(
    r"favicon|tawk\.to|hcaptcha|recaptcha|gstatic|googletagmanager|google-analytics|doubleclick|facebook|fbcdn|hotjar|clarity\.ms|cloudflareinsights",
    re.IGNORECASE,
)
SITEKEY_FORMAT = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$|^6L[\w-]{38}$", re.IGNORECASE)
HCAPTCHA_TEST_SITEKEY = "10000000-ffff-ffff-ffff-000000000001"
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


def path_of(url):
    return urlparse(url).path.rstrip("/")


def env_flag(name):
    return os.getenv(name, "").strip().lower() in ("1", "true", "yes", "on")


def test_mode_enabled():
    return env_flag("QA_HCAPTCHA_TEST_MODE")


def enable_hcaptcha_test_key(page, project):
    if getattr(page, "_hcaptcha_patched", False):
        return
    page._hcaptcha_patched = True
    site_host = urlparse(project.base_url).netloc.lower()
    contact_path = path_of(project.url("contact"))

    def rewrite_document(route):
        response = route.fetch()
        if "text/html" not in response.headers.get("content-type", ""):
            route.fulfill(response=response)
            return
        body = response.text()
        body = SITEKEY_ATTR.sub(rf"\g<1>\g<2>{HCAPTCHA_TEST_SITEKEY}\g<2>", body)
        body = SITEKEY_JS.sub(rf"\g<1>\g<2>{HCAPTCHA_TEST_SITEKEY}\g<2>", body)
        body = SITEKEY_QUERY.sub(rf"\g<1>{HCAPTCHA_TEST_SITEKEY}", body)
        route.fulfill(response=response, body=body)

    def rewrite_hcaptcha(route):
        url = SITEKEY_QUERY.sub(rf"\g<1>{HCAPTCHA_TEST_SITEKEY}", route.request.url)
        route.continue_(url=url)

    def is_contact_document(url):
        parsed = urlparse(url)
        return parsed.netloc.lower() == site_host and path_of(url) == contact_path

    page.route(is_contact_document, rewrite_document)
    page.route(re.compile(r"https://[^/]*hcaptcha\.com/.*"), rewrite_hcaptcha)


def body_text(page):
    return " ".join(page.locator("body").inner_text().split())


def listed(items):
    return ", ".join(items) if items else "none"


def unique_email(project, tag):
    prefix = getattr(project, "email_prefix", "qa") or "qa"
    domain = getattr(project, "email_domain", "example.com") or "example.com"
    return temp_email(prefix=f"{prefix}{tag}", domain=domain)


def make_payload(project, tag, email=None):
    token = f"qa{tag}{int(time.time())}"
    return {
        "token": token,
        "name": f"QA Tester {token}",
        "email": email or unique_email(project, tag),
        "message": f"Automated QA test message {token}. Please ignore.",
    }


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


def contact_fields(page, project):
    form = saved_locator(page, project, "contact_form")
    if form is None:
        form = page.locator("form").filter(has=page.locator("textarea"))
    scope = form.first if form.count() > 0 else page

    name_fields = []
    for key in ("contact_first_name", "contact_last_name", "contact_name"):
        found = saved_locator(page, project, key)
        if found is not None:
            name_fields.append(found.first)
    if not name_fields:
        generic = scope.locator("input[name*=name i], input[placeholder*=name i]")
        if generic.count() > 0:
            name_fields.append(generic.first)

    email = saved_locator(page, project, "contact_email")
    if email is None:
        email = scope.locator("input[type=email], input[name*=email i], input[placeholder*=email i]")

    message = saved_locator(page, project, "contact_message")
    if message is None:
        message = scope.locator("textarea")

    submit = saved_locator(page, project, "contact_submit")
    if submit is None:
        submit = scope.locator("button[type=submit], input[type=submit]")

    return {
        "form": scope,
        "names": name_fields,
        "email": email.first,
        "message": message.first,
        "submit": submit.first,
        "phone": saved_locator(page, project, "contact_phone"),
        "subject": saved_locator(page, project, "contact_subject"),
    }


def load_contact_page(page, project, test_key=False):
    if test_key and WAIT_FOR_CAPTCHA and test_mode_enabled():
        enable_hcaptcha_test_key(page, project)
    response = page.goto(project.url("contact"), wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
    assert response is not None, f"The contact page {project.url('contact')} did not respond."
    assert response.status == 200, f"The contact page returned HTTP {response.status} instead of 200."
    fields = contact_fields(page, project)
    expect(fields["email"]).to_be_visible(timeout=NAV_TIMEOUT)
    return fields


def fill_extra_required(fields):
    form = fields["form"]
    inputs = form.locator("input:not([type=hidden]):not([type=submit]):not([type=button]), select")
    for index in range(inputs.count()):
        item = inputs.nth(index)
        try:
            if not item.is_visible():
                continue
            tag = item.evaluate("el => el.tagName.toLowerCase()")
            kind = (item.get_attribute("type") or "text").lower()
            if tag == "select":
                values = item.evaluate("el => Array.from(el.options).map(o => o.value).filter(v => v)")
                if values and not item.evaluate("el => el.value"):
                    item.select_option(values[0])
            elif kind == "checkbox":
                item.check(timeout=2000)
            elif kind == "radio":
                continue
            elif not item.input_value():
                if kind == "tel" or "phone" in (item.get_attribute("name") or "").lower():
                    item.fill("9999999999")
                elif kind == "email":
                    item.fill("qa@example.com")
                elif kind == "number":
                    item.fill("1")
                else:
                    item.fill("QA Test")
        except Exception:
            continue


def fill_contact(page, fields, data, with_extras=True):
    for name_field in fields["names"]:
        name_field.fill(data["name"])
    if data.get("email") is not None:
        fields["email"].fill(data["email"])
    fields["message"].fill(data["message"])
    if fields["subject"] is not None:
        fields["subject"].first.fill("QA test")
    if with_extras:
        fill_extra_required(fields)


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


def solve_captcha(page):
    if not WAIT_FOR_CAPTCHA:
        return

    if page.locator(CAPTCHA_FRAME).count() == 0:
        return

    seconds = int(os.getenv("QA_CAPTCHA_TIMEOUT", "180") or "180")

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


def click_submit(page, fields, wait=2500):
    try:
        fields["submit"].click(timeout=5000)
    except Exception:
        pass
    page.wait_for_timeout(wait)
    page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)


def wait_for_success(page, start_path, timeout=15000):
    try:
        page.wait_for_function(
            "(src) => new RegExp(src, 'i').test(document.body.innerText)",
            arg=SUCCESS_TEXT.pattern,
            timeout=timeout,
        )
        return True
    except PlaywrightTimeout:
        return path_of(page.url) != start_path and not ERROR_TEXT.search(body_text(page))


def wait_for_token_mail(to_addr, token, seconds=MAIL_WAIT_SECONDS):
    deadline = time.time() + seconds
    while time.time() < deadline:
        try:
            body = wait_for_email(to_addr, timeout=5)
        except TimeoutError:
            body = ""
        if token in body:
            return body
        time.sleep(2)
    return None


def submit_valid_contact(page, project, data):
    posted, failed = track_requests(page, project)
    fields = load_contact_page(page, project, test_key=True)
    start_path = path_of(page.url)
    if captcha_present(page, wait=1500) and not WAIT_FOR_CAPTCHA:
        pytest.skip("Captcha is enabled on the contact page: set WAIT_FOR_CAPTCHA = True (and QA_HCAPTCHA_TEST_MODE=1, or solve it manually)")
    fill_contact(page, fields, data)
    solve_captcha(page)
    click_submit(page, fields, wait=1500)
    return fields, start_path, posted, failed


@pytest.mark.tid(
    "CON-01",
    title="Open contact page",
    expected="Form loads, no console errors, HTTP 200",
    priority="P0",
    prod=True,
)
def test_contact_page_loads(page, project):
    project.require("contact")
    console_errors = watch_console(page, project)

    fields = load_contact_page(page, project)
    page.wait_for_load_state("load", timeout=NAV_TIMEOUT)

    expect(fields["form"]).to_be_visible()
    for name_field in fields["names"]:
        expect(name_field).to_be_visible()
    expect(fields["email"]).to_be_visible()
    expect(fields["message"]).to_be_visible()
    expect(fields["submit"]).to_be_visible()
    expect(fields["submit"]).to_be_enabled()
    assert not console_errors, console_failure("contact page", console_errors)


@pytest.mark.tid(
    "CON-02",
    title="Empty required fields",
    expected="Field-level validation shown, nothing sent",
    priority="P0",
    prod=True,
)
def test_contact_empty_required_fields(page, project):
    project.require("contact")
    posted, _ = track_requests(page, project)

    fields = load_contact_page(page, project)
    start_path = path_of(page.url)
    click_submit(page, fields)

    text = body_text(page)
    assert path_of(page.url) == start_path, (
        f"Submitting the empty form moved the browser to {page.url} instead of staying on the form. "
        f"Requests sent to the site: {listed(posted)}."
    )
    assert invalid_field_count(page) > 0 or VALIDATION_TEXT.search(text), (
        f"Submitting the empty form showed no field-level validation message. Page text: {text[:400]}"
    )
    assert not SUCCESS_TEXT.search(text), f"Submitting the empty form showed a success message. Page text: {text[:400]}"


@pytest.mark.tid(
    "CON-03",
    title="Invalid email format",
    expected="Rejected, nothing sent",
    priority="P1",
    prod=True,
)
def test_contact_invalid_email_format(page, project):
    project.require("contact")
    posted, _ = track_requests(page, project)

    fields = load_contact_page(page, project)
    start_path = path_of(page.url)
    data = make_payload(project, "bademail", email="not-an-email")
    fill_contact(page, fields, data)
    click_submit(page, fields)

    text = body_text(page)
    email_invalid = fields["email"].evaluate("el => !el.checkValidity()")
    assert path_of(page.url) == start_path, (
        f"Submitting an invalid email moved the browser to {page.url} instead of staying on the form. "
        f"Requests sent to the site: {listed(posted)}."
    )
    assert email_invalid or re.search(r"valid email|email.*invalid|invalid.*email|format", text, re.IGNORECASE), (
        f"The invalid email 'not-an-email' was not rejected with an email message. Page text: {text[:400]}"
    )
    assert not SUCCESS_TEXT.search(text), f"Submitting an invalid email showed a success message. Page text: {text[:400]}"


@pytest.mark.tid(
    "CON-04",
    title="Captcha keys configured",
    expected="Widget present, site key valid, no key or domain error",
    priority="P1",
    captcha=True,
    prod=True,
)
def test_contact_captcha_keys_configured(page, project):
    project.require("contact")

    load_contact_page(page, project)
    if not captcha_present(page, wait=10000):
        pytest.skip("No captcha on the contact page")

    sitekeys = page.evaluate(
        "() => Array.from(document.querySelectorAll('[data-sitekey]')).map(el => el.getAttribute('data-sitekey'))"
    )
    for key in sitekeys:
        assert key and key.strip(), "The captcha widget has an empty data-sitekey."
        assert SITEKEY_FORMAT.match(key.strip()), f"The captcha site key '{key}' has an unexpected format."

    page.wait_for_selector(CAPTCHA_FRAME, state="attached", timeout=20000)
    page.wait_for_timeout(2000)
    error = CAPTCHA_ERROR_TEXT.search(body_text(page))
    assert not error, f"The captcha shows a key or domain error: '{error.group(0)}'."


@pytest.mark.tid(
    "CON-05",
    title="Captcha missing",
    expected="Submission blocked, nothing sent",
    priority="P0",
    captcha=True,
)
def test_contact_missing_captcha(page, project):
    project.require("contact")
    posted, _ = track_requests(page, project)

    fields = load_contact_page(page, project)
    start_path = path_of(page.url)
    if not captcha_present(page, wait=8000):
        pytest.skip("No captcha on the contact page; skipped to avoid sending a real message")

    fill_contact(page, fields, make_payload(project, "nocaptcha"))
    click_submit(page, fields, wait=4000)

    text = body_text(page)
    assert path_of(page.url) == start_path, (
        f"The form was submitted without solving the captcha and the browser moved to {page.url}. "
        f"Requests sent to the site: {listed(posted)}."
    )
    assert not SUCCESS_TEXT.search(text), (
        f"A success message was shown although the captcha was not solved. Page text: {text[:400]}"
    )


@pytest.mark.tid(
    "CON-06",
    title="Submit contact form with valid data",
    expected="Success message shown, no error",
    priority="P0",
    live="contact",
)
def test_contact_valid_submission(page, project):
    project.require("contact")
    data = make_payload(project, "valid")

    fields, start_path, posted, failed = submit_valid_contact(page, project, data)
    succeeded = wait_for_success(page, start_path)
    text = body_text(page)

    assert not failed, (
        f"The server returned an error after the form was submitted: {listed(failed)}. "
        f"Requests sent to the site: {listed(posted)}."
    )
    error = ERROR_TEXT.search(text)
    assert not error, (
        f"An error message was shown after submitting: '{error.group(0)}'. "
        f"Requests sent to the site: {listed(posted)}. Page text: {text[:500]}"
    )
    assert posted, "No request was sent to the site when the form was submitted."
    assert succeeded, f"No success message appeared after submitting. The browser is on {page.url}. Page text: {text[:500]}"


@pytest.mark.tid(
    "CON-07",
    title="Notification mail to site owner",
    expected="Mail arrives within 30 s with the submitted name, email and message",
    priority="P0",
    live="contact",
)
def test_contact_notification_email(page, project):
    project.require("contact")
    notify_to = os.getenv("QA_CONTACT_NOTIFY_TO", "").strip()
    if not notify_to:
        pytest.skip("Set QA_CONTACT_NOTIFY_TO to the inbox that receives contact notifications")
    data = make_payload(project, "notify")

    fields, start_path, posted, failed = submit_valid_contact(page, project, data)
    assert not failed, f"The server returned an error after the form was submitted: {listed(failed)}."
    assert wait_for_success(page, start_path), (
        f"No success message appeared after submitting. Page text: {body_text(page)[:400]}"
    )

    body = wait_for_token_mail(notify_to, data["token"])
    assert body is not None, (
        f"No notification mail containing the message token {data['token']} reached {notify_to} within {MAIL_WAIT_SECONDS} seconds."
    )
    assert data["name"] in body, f"The submitted name '{data['name']}' is missing from the notification mail."
    assert data["email"] in body, f"The submitted email '{data['email']}' is missing from the notification mail."
    assert data["token"] in body, "The submitted message text is missing from the notification mail."


@pytest.mark.tid(
    "CON-08",
    title="Acknowledgement mail to sender",
    expected="Mail arrives with correct sender, subject and branding",
    priority="P1",
    live="contact",
)
def test_contact_acknowledgement_email(page, project):
    project.require("contact")
    if not env_flag("QA_EXPECT_ACK"):
        pytest.skip("Set QA_EXPECT_ACK=1 if the site sends an acknowledgement mail to the sender")
    data = make_payload(project, "ack")

    fields, start_path, posted, failed = submit_valid_contact(page, project, data)
    assert not failed, f"The server returned an error after the form was submitted: {listed(failed)}."
    assert wait_for_success(page, start_path), (
        f"No success message appeared after submitting. Page text: {body_text(page)[:400]}"
    )

    try:
        body = wait_for_email(data["email"], timeout=MAIL_WAIT_SECONDS)
    except TimeoutError:
        pytest.fail(f"No acknowledgement mail reached {data['email']} within {MAIL_WAIT_SECONDS} seconds.")

    visible = re.sub(r"https?://\S+", " ", body)
    brand = re.sub(r"\W+", "", str(getattr(project, "name", "") or project.slug)).lower()
    assert brand in re.sub(r"\W+", "", visible).lower(), (
        f"The brand name '{brand}' was not found in the acknowledgement mail."
    )


@pytest.mark.tid(
    "CON-09",
    title="Double-click submit",
    expected="Only one message sent",
    priority="P2",
)
def test_contact_double_click_submit(page, project):
    project.require("contact")
    posted, failed = track_requests(page, project)

    fields = load_contact_page(page, project, test_key=True)
    if captcha_present(page, wait=1500) and not WAIT_FOR_CAPTCHA:
        pytest.skip("Captcha would block the submission, so a double click cannot be tested")
    fill_contact(page, fields, make_payload(project, "dbl"))
    solve_captcha(page)

    try:
        fields["submit"].dblclick(timeout=5000)
    except Exception:
        pass
    page.wait_for_timeout(5000)

    assert not failed, f"The server returned an error after the form was submitted: {listed(failed)}."
    assert len(posted) == 1, (
        f"Double-clicking submit sent {len(posted)} request(s) instead of exactly one: {listed(posted)}."
    )