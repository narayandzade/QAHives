"""QA user login for flows that need a signed-in user (checkout, cart, account pages)."""

import os
from urllib.parse import urlparse

NAV_TIMEOUT = 100000


def path_of(url):
    return urlparse(url).path.rstrip("/")


def qa_user():
    email = (os.environ.get("QA_USER_EMAIL") or "").strip()
    password = os.environ.get("QA_USER_PASSWORD") or ""
    return email, password


def sign_in_user(page, project):
    """
    Logs in with the QA user through the project's own login form: the same url and
    selectors (login_email, login_password, login_submit) the login tests use.
    Returns None when the browser left the login page, otherwise the reason it failed.
    """
    email, password = qa_user()
    login_path = path_of(project.url("login"))
    step = "open the login page"
    try:
        page.goto(project.url("login"), wait_until="domcontentloaded", timeout=NAV_TIMEOUT)
        step = "fill the email"
        page.fill(project.sel("login_email"), email, timeout=15000)
        step = "fill the password"
        page.fill(project.sel("login_password"), password, timeout=15000)
        step = "click the login button"
        page.click(project.sel("login_submit"), timeout=15000)
        step = "wait for the redirect after login"
        page.wait_for_url(lambda url: path_of(url) != login_path, timeout=NAV_TIMEOUT)
        page.wait_for_load_state("domcontentloaded", timeout=NAV_TIMEOUT)
    except Exception as error:
        try:
            text = " ".join(page.locator("body").inner_text(timeout=2000).split())[:200]
        except Exception:
            text = ""
        return f"it failed to {step} and the browser is on {page.url} ({type(error).__name__}). Page text: {text}"
    return None