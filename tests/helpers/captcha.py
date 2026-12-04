import os
import re
from urllib.parse import urlparse

import pytest
from playwright.sync_api import TimeoutError as PlaywrightTimeout

HCAPTCHA_TEST_SITEKEY = "10000000-ffff-ffff-ffff-000000000001"
RECAPTCHA_TEST_SITEKEY = "6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI"

WIDGET = (
    "[data-sitekey], .h-captcha, .g-recaptcha, iframe[src*='hcaptcha'], "
    "iframe[src*='recaptcha'], iframe[title*='captcha' i]"
)
FRAME = "iframe[src*='hcaptcha'], iframe[src*='recaptcha'], iframe[title*='captcha' i]"
SOLVED_JS = """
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
HCAPTCHA_KEY = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
RECAPTCHA_KEY = re.compile(r"^6L[\w-]{38}$")
ATTR_KEY = re.compile(r"""(data-sitekey\s*=\s*)(["'])([^"']*)\2""", re.IGNORECASE)
JS_KEY = re.compile(r"""(sitekey["']?\s*[:=]\s*)(["'])([^"']+)\2""", re.IGNORECASE)
REJECTED = re.compile(
    r"captcha\s*(verification\s*)?(failed|invalid|required|error)|robot|h-captcha-response|g-recaptcha-response"
    r"|(complete|verify|solve).{0,30}captcha",
    re.IGNORECASE,
)


def mode():
    value = os.getenv("QA_CAPTCHA_MODE", "").strip().lower()
    if value in ("skip", "testkeys", "manual"):
        return value
    if os.getenv("QA_HCAPTCHA_TEST_MODE", "").strip().lower() in ("1", "true", "yes", "on"):
        return "testkeys"
    return "skip"


def hcaptcha_test_key():
    return os.getenv("HCAPTCHA_TEST_SITEKEY", "").strip() or HCAPTCHA_TEST_SITEKEY


def recaptcha_test_key():
    return os.getenv("RECAPTCHA_TEST_SITEKEY", "").strip() or RECAPTCHA_TEST_SITEKEY


def swap_key(value):
    text = value.strip()
    if RECAPTCHA_KEY.match(text):
        return recaptcha_test_key()
    if HCAPTCHA_KEY.match(text):
        return hcaptcha_test_key()
    return value


def rewrite_html(body):
    body = ATTR_KEY.sub(lambda m: m.group(1) + m.group(2) + swap_key(m.group(3)) + m.group(2), body)
    body = JS_KEY.sub(lambda m: m.group(1) + m.group(2) + swap_key(m.group(3)) + m.group(2), body)
    return body


def prepare(page, project):
    if mode() != "testkeys" or getattr(page, "_qa_keys_ready", False):
        return
    host = urlparse(project.base_url).netloc.lower()
    targets = set()
    for key in ("login", "register"):
        try:
            targets.add(urlparse(project.url(key)).path.rstrip("/"))
        except Exception:
            continue

    def matches(url):
        parsed = urlparse(url)
        return parsed.netloc.lower() == host and parsed.path.rstrip("/") in targets

    def handler(route):
        request = route.request
        if request.method != "GET" or request.resource_type != "document":
            route.continue_()
            return
        try:
            response = route.fetch(max_redirects=0)
        except Exception:
            route.continue_()
            return
        if "text/html" not in response.headers.get("content-type", ""):
            route.fulfill(response=response)
            return
        route.fulfill(response=response, body=rewrite_html(response.text()))

    page.route(matches, handler)
    try:
        page._qa_keys_ready = True
    except Exception:
        pass


def present(page, wait=8000):
    try:
        page.wait_for_selector(WIDGET, state="attached", timeout=wait)
        return True
    except PlaywrightTimeout:
        return False


def provider(page):
    if page.locator(".h-captcha, iframe[src*='hcaptcha']").count() > 0:
        return "hcaptcha"
    if page.locator(".g-recaptcha, iframe[src*='recaptcha']").count() > 0:
        return "recaptcha"
    return None


def click_test_widget(page):
    try:
        page.wait_for_selector(FRAME, state="attached", timeout=20000)
    except PlaywrightTimeout:
        pytest.fail("The captcha frame did not load, so the test key could not be used.")
    if provider(page) == "recaptcha":
        anchor = "iframe[src*='recaptcha/api2/anchor'], iframe[title='reCAPTCHA']"
        button = "#recaptcha-anchor"
    else:
        anchor = "iframe[src*='hcaptcha.com'][src*='checkbox']"
        button = "#checkbox"
    try:
        page.wait_for_selector(anchor, state="attached", timeout=10000)
    except PlaywrightTimeout:
        return "invisible"
    try:
        page.frame_locator(anchor).first.locator(button).click(timeout=20000)
        page.wait_for_function(SOLVED_JS, timeout=30000)
    except PlaywrightTimeout:
        pytest.fail(
            "The captcha checkbox was clicked but no token appeared. QA_CAPTCHA_MODE=testkeys needs the page "
            "to render the checkbox widget with the vendor test site key."
        )
    return "solved"


def solve(page, skip=True, seconds=None):
    limit = seconds or int(os.getenv("QA_CAPTCHA_TIMEOUT", "180") or "180")
    if not present(page, wait=2000):
        return "none"
    current = mode()
    if current == "skip":
        if skip:
            pytest.skip(
                "A captcha is present: set QA_CAPTCHA_MODE=testkeys (the server must use the vendor test secret) "
                "or QA_CAPTCHA_MODE=manual."
            )
        return "unsolved"
    if current == "manual":
        print(f"\n>>> SOLVE THE CAPTCHA in the browser window now. Waiting up to {limit}s...", flush=True)
        try:
            page.wait_for_function(SOLVED_JS, timeout=limit * 1000)
        except PlaywrightTimeout:
            pytest.fail(f"The captcha was not solved within {limit} seconds. The browser is still on {page.url}.")
        print(">>> Captcha solved, continuing.", flush=True)
        return "solved"
    return click_test_widget(page)


def rejection_hint():
    if mode() == "testkeys":
        return (
            "The server rejected the captcha token. QA_CAPTCHA_MODE=testkeys only works when the staging server "
            "uses the vendor test secret key that matches the test site key."
        )
    return "The server rejected the captcha token."