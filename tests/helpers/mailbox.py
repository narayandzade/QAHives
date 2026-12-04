"""Test emails: unique addresses, reading the QA inbox over IMAP or Mailpit, and checking mail content and templates."""
import email as emaillib
import imaplib
import json
import os
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from email.header import decode_header, make_header
from html import unescape

IMAP_FOLDERS = ("INBOX", "INBOX.Junk", "INBOX.spam", "Junk", "Spam", "[Gmail]/Spam")
LOCAL_HOSTS = ("localhost", "127.0.0.1", "0.0.0.0", "::1")
LOCAL_SUFFIXES = (".local", ".localhost", ".test", ".invalid", ".example")
URL_PATTERN = re.compile(r"""https?://[^\s"'<>]+""")
PLACEHOLDER = re.compile(r"\{\{.*?\}\}|\{%.*?%\}|\[\[.*?\]\]|\$\{[^}]*\}|<%.*?%>|%\w+%|\{\$?\w+\}")
BROKEN_VALUE = re.compile(r"\b(?:undefined|NaN|null)\b")
EMPTY_GREETING = re.compile(r"\b(?:hello|hi|dear)\s+,", re.IGNORECASE)


@dataclass
class Mail:
    to: str = ""
    sender: str = ""
    subject: str = ""
    text: str = ""
    html: str = ""
    auth: str = ""
    seconds: float = 0.0

    @property
    def body(self) -> str:
        return "\n".join(part for part in (self.text, self.html) if part)


def temp_email(prefix="qa", domain="example.com"):
    tag = f"{prefix}{int(time.time() * 1000)}"
    base = os.environ.get("QA_TEST_EMAIL", "").strip()
    if "@" in base:
        local, host = base.split("@", 1)
        return f"{local}+{tag}@{host}"
    return f"{tag}@{domain}"


def new_password():
    return os.environ.get("QA_NEW_ACCOUNT_PASSWORD", "Qa!Test12345")


def mail_mode():
    return os.environ.get("QA_MAIL_MODE", "").strip().lower()


def _header(value):
    if not value:
        return ""
    try:
        return str(make_header(decode_header(str(value))))
    except Exception:
        return str(value)


def _parse(msg):
    texts = []
    htmls = []
    for part in msg.walk():
        kind = part.get_content_type()
        if kind not in ("text/plain", "text/html"):
            continue
        if part.get_content_disposition() == "attachment":
            continue
        payload = part.get_payload(decode=True)
        if not isinstance(payload, bytes):
            continue
        decoded = payload.decode(part.get_content_charset() or "utf-8", "replace")
        if kind == "text/html":
            htmls.append(decoded)
        else:
            texts.append(decoded)
    return Mail(
        to=_header(msg.get("To")),
        sender=_header(msg.get("From")),
        subject=_header(msg.get("Subject")),
        text="\n".join(texts),
        html="\n".join(htmls),
        auth=" ".join(str(item) for item in (msg.get_all("Authentication-Results") or [])),
    )


def _from_imap(to_addr):
    host = os.environ["QA_IMAP_HOST"].strip()
    port = int(os.environ.get("QA_IMAP_PORT") or 993)
    with imaplib.IMAP4_SSL(host, port) as imap:
        imap.login(os.environ["QA_IMAP_USER"].strip(), os.environ["QA_IMAP_PASSWORD"])
        for folder in IMAP_FOLDERS:
            status, _ = imap.select(f'"{folder}"', readonly=True)
            if status != "OK":
                continue
            status, data = imap.search(None, "TO", f'"{to_addr}"')
            raw = data[0] if status == "OK" and data else None
            ids = raw.split() if isinstance(raw, bytes) else []
            if not ids:
                continue
            message_id = ids[-1].decode("ascii", "ignore")
            status, msg_data = imap.fetch(message_id, "(RFC822)")
            if status != "OK" or not msg_data:
                continue
            for item in msg_data:
                if isinstance(item, tuple) and len(item) > 1 and isinstance(item[1], bytes):
                    return _parse(emaillib.message_from_bytes(item[1]))
    return None


def _get_json(url):
    with urllib.request.urlopen(url, timeout=10) as r:
        return json.load(r)


def _from_mailpit(to_addr):
    api = (
        os.environ.get("QA_MAILPIT_API_URL") or os.environ.get("MAILPIT_API_URL") or "http://127.0.0.1:8025"
    ).strip().rstrip("/")
    found = _get_json(f"{api}/api/v1/search?query={urllib.parse.quote('to:' + to_addr)}")
    msgs = found.get("messages") or []
    if not msgs:
        return None
    full = _get_json(f"{api}/api/v1/message/{msgs[0]['ID']}")
    sender = full.get("From") or {}
    headers = full.get("Headers") or {}
    return Mail(
        to=to_addr,
        sender=f"{sender.get('Name') or ''} <{sender.get('Address') or ''}>".strip(),
        subject=full.get("Subject") or "",
        text=full.get("Text") or "",
        html=full.get("HTML") or "",
        auth=" ".join(str(item) for item in (headers.get("Authentication-Results") or [])),
    )


def imap_ready():
    return bool(os.environ.get("QA_IMAP_HOST") and os.environ.get("QA_IMAP_USER") and os.environ.get("QA_IMAP_PASSWORD"))


def wait_for_mail(to_addr, timeout=120):
    import pytest

    mode = mail_mode()
    if mode == "mailpit":
        fetch = _from_mailpit
        pause = 2
    elif mode in ("", "imap") and imap_ready():
        fetch = _from_imap
        pause = 5
    else:
        pytest.skip("no mailbox access configured; set Mail mode and IMAP or Mailpit on the Settings page")
    started = time.time()
    deadline = started + timeout
    last_error = None
    while time.time() < deadline:
        try:
            found = fetch(to_addr)
            if found is not None and (found.text or found.html or found.subject):
                found.seconds = round(time.time() - started, 1)
                return found
        except Exception as exc:
            last_error = exc
        time.sleep(pause)
    raise TimeoutError(f"no email for {to_addr} within {timeout}s" + (f" (last error: {last_error})" if last_error else ""))


def wait_for_email(to_addr, timeout=120):
    return wait_for_mail(to_addr, timeout=timeout).body


def links_in(body):
    return [u.replace("&amp;", "&").rstrip(".,)") for u in URL_PATTERN.findall(body)]


def first_link(body, hints=("verify", "confirm", "activate", "token")):
    text = body.body if isinstance(body, Mail) else body
    links = links_in(text)
    for url in links:
        if any(h in url.lower() for h in hints):
            return url
    raise ValueError("no verification link found in the email")


def visible_text(html):
    cleaned = re.sub(r"(?is)<(style|script|head)\b.*?</\1>", " ", html)
    cleaned = re.sub(r"(?s)<[^>]+>", " ", cleaned)
    return " ".join(unescape(cleaned).split())


def template_report(mail, brand="", host="", subject_hint="", from_hint=""):
    problems = []
    notes = []
    subject = mail.subject.strip()
    plain = " ".join(mail.text.split())
    shown = visible_text(mail.html) if mail.html else plain

    if not subject:
        problems.append("The subject is empty.")
    if not mail.sender.strip():
        problems.append("The sender is empty.")
    if not shown:
        problems.append("The mail has no readable body.")
    if subject_hint and subject_hint.lower() not in subject.lower():
        problems.append(f"The subject '{subject}' does not contain '{subject_hint}'.")
    if from_hint and from_hint.lower() not in mail.sender.lower():
        problems.append(f"The sender '{mail.sender}' does not contain '{from_hint}'.")
    if brand:
        squashed = re.sub(r"\W+", "", brand).lower()
        pool = re.sub(r"\W+", "", f"{mail.sender} {subject} {shown}").lower()
        if squashed not in pool:
            problems.append(f"The brand name '{brand}' is not in the sender, subject or body.")

    for label, value in (("subject", subject), ("body", shown), ("plain text", plain)):
        found = PLACEHOLDER.search(value)
        if found:
            problems.append(f"Unreplaced template placeholder in the {label}: '{found.group(0)[:60]}'.")
        broken = BROKEN_VALUE.search(value)
        if broken:
            problems.append(f"The {label} contains the broken value '{broken.group(0)}'.")
        if EMPTY_GREETING.search(value):
            problems.append(f"The {label} has an empty greeting such as 'Hello ,' (the name is missing).")

    links = list(dict.fromkeys(links_in(mail.body)))
    if not links:
        problems.append("The mail contains no links.")
    site_host = host.lower()
    site_root = ".".join(site_host.split(".")[-2:]) if site_host else ""
    for url in links:
        parsed = urllib.parse.urlparse(url)
        name = (parsed.hostname or "").lower()
        if name in LOCAL_HOSTS or name.endswith(LOCAL_SUFFIXES):
            problems.append(f"A link points to a local or test host: {url[:120]}")
        if re.search(r"[{}]|%7B|%7D|undefined", url, re.IGNORECASE):
            problems.append(f"A link contains an unreplaced value: {url[:120]}")
        if site_host and name and name != site_host and ".".join(name.split(".")[-2:]) == site_root:
            notes.append(f"A link points to {name} instead of {site_host}: the mail may use the wrong environment URL.")
        if site_host and parsed.scheme == "http" and name == site_host:
            notes.append(f"A link to the site uses http:// instead of https://: {url[:120]}")

    if mail.html:
        hrefs = re.findall(r"""(?i)<a\b[^>]*?\bhref\s*=\s*["']([^"']*)["']""", mail.html)
        dummy = [h for h in hrefs if h.strip() in ("", "#") or h.strip().lower().startswith("javascript:")]
        if dummy:
            notes.append(f"{len(dummy)} link(s) have an empty, '#' or javascript: href.")
        no_src = 0
        no_alt = 0
        weak_src = 0
        for tag in re.findall(r"(?i)<img\b[^>]*>", mail.html):
            source = re.search(r"""(?i)\bsrc\s*=\s*["']([^"']*)["']""", tag)
            value = source.group(1).strip() if source else ""
            if not value:
                no_src += 1
            elif value.startswith("/") or value.lower().startswith("http://"):
                weak_src += 1
            if not re.search(r"(?i)\balt\s*=", tag):
                no_alt += 1
        if no_src:
            notes.append(f"{no_src} image(s) have no src.")
        if weak_src:
            notes.append(f"{weak_src} image(s) use a relative or http:// URL that mail clients may not load.")
        if no_alt:
            notes.append(f"{no_alt} image(s) have no alt text.")
        if not re.search(r"(?i)<html", mail.html):
            notes.append("The HTML part has no <html> tag.")
        if not mail.text.strip():
            notes.append("The mail has no plain-text alternative.")
    else:
        notes.append("The mail has no HTML part; it is plain text only.")

    if mail.auth:
        lowered = mail.auth.lower()
        for tag in ("spf", "dkim", "dmarc"):
            if f"{tag}=pass" not in lowered:
                notes.append(f"{tag.upper()} did not pass in the Authentication-Results header.")

    return problems, notes