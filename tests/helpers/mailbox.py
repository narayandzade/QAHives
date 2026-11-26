"""Test emails: unique addresses for forms, passwords, and reading the QA inbox over IMAP or Mailpit."""
import email as emaillib
import imaplib
import json
import os
import re
import time
import urllib.parse
import urllib.request

IMAP_FOLDERS = ("INBOX", "INBOX.Junk", "INBOX.spam", "Junk", "Spam", "[Gmail]/Spam")


def temp_email(prefix="qa", domain="example.com"):
    tag = f"{prefix}{int(time.time())}"
    base = os.environ.get("QA_TEST_EMAIL", "").strip()
    if "@" in base:
        local, host = base.split("@", 1)
        return f"{local}+{tag}@{host}"
    return f"{tag}@{domain}"


def new_password():
    return os.environ.get("QA_NEW_ACCOUNT_PASSWORD", "Qa!Test12345")


def mail_mode():
    return os.environ.get("QA_MAIL_MODE", "").strip().lower()


def _bodies(msg):
    parts = []
    for part in msg.walk():
        if part.get_content_type() in ("text/plain", "text/html"):
            payload = part.get_payload(decode=True) or b""
            parts.append(payload.decode(part.get_content_charset() or "utf-8", "replace"))
    return "\n".join(parts)


def _from_imap(to_addr):
    with imaplib.IMAP4_SSL(os.environ["QA_IMAP_HOST"].strip()) as imap:
        imap.login(os.environ["QA_IMAP_USER"].strip(), os.environ["QA_IMAP_PASSWORD"])
        for folder in IMAP_FOLDERS:
            status, _ = imap.select(f'"{folder}"', readonly=True)
            if status != "OK":
                continue
            status, data = imap.search(None, "TO", f'"{to_addr}"')
            ids = data[0].split() if status == "OK" and data and data[0] else []
            if ids:
                _, msg_data = imap.fetch(ids[-1], "(RFC822)")
                return _bodies(emaillib.message_from_bytes(msg_data[0][1]))
    return None


def _get_json(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def _from_mailpit(to_addr):
    api = (os.environ.get("QA_MAILPIT_API_URL") or os.environ.get("MAILPIT_API_URL") or "http://127.0.0.1:8025").strip().rstrip("/")
    found = _get_json(f"{api}/api/v1/search?query={urllib.parse.quote('to:' + to_addr)}")
    msgs = found.get("messages") or []
    if not msgs:
        return None
    full = _get_json(f"{api}/api/v1/message/{msgs[0]['ID']}")
    return (full.get("Text") or "") + "\n" + (full.get("HTML") or "")


def imap_ready():
    return bool(os.environ.get("QA_IMAP_HOST") and os.environ.get("QA_IMAP_USER") and os.environ.get("QA_IMAP_PASSWORD"))


def wait_for_email(to_addr, timeout=120):
    import pytest

    mode = mail_mode()
    if mode == "mailpit":
        fetch = _from_mailpit
    elif mode in ("", "imap") and imap_ready():
        fetch = _from_imap
    else:
        pytest.skip("no mailbox access configured; set Mail mode and IMAP or Mailpit on the Settings page")
    deadline, last_error = time.time() + timeout, None
    while time.time() < deadline:
        try:
            body = fetch(to_addr)
            if body:
                return body
        except Exception as exc:
            last_error = exc
        time.sleep(5)
    raise TimeoutError(f"no email for {to_addr} within {timeout}s" + (f" (last error: {last_error})" if last_error else ""))


def first_link(body, hints=("verify", "confirm", "activate", "token")):
    links = [u.replace("&amp;", "&").rstrip(".,)") for u in re.findall(r"https?://[^\s\"'<>]+", body)]
    for url in links:
        if any(h in url.lower() for h in hints):
            return url
    raise ValueError("no verification link found in the email")