from sqlalchemy.orm import Session

from app.models.setting import Setting

SECURITY_OPTIONS = ["starttls", "ssl", "none"]
DEFAULT_PORTS = {"starttls": 587, "ssl": 465, "none": 25}

GROUPS = [
    {
        "title": "Login (all sites)",
        "fields": [
            {"key": "login_email", "label": "Login email", "env": "QA_USER_EMAIL", "type": "email"},
            {"key": "login_password", "label": "Login password", "env": "QA_USER_PASSWORD", "type": "password"},
        ],
    },
    {
        "title": "Register and Contact Us (all sites)",
        "fields": [
            {"key": "form_email", "label": "Email used in Register and Contact forms", "env": "QA_TEST_EMAIL", "type": "email"},
            {"key": "contact_notify_to", "label": "Contact notification inbox", "env": "QA_CONTACT_NOTIFY_TO", "type": "email"},
            {"key": "first_name", "label": "First name", "env": "QA_FIRST_NAME", "type": "text"},
            {"key": "last_name", "label": "Last name", "env": "QA_LAST_NAME", "type": "text"},
            {"key": "new_account_password", "label": "Password for newly registered accounts", "env": "QA_NEW_ACCOUNT_PASSWORD", "type": "password"},
        ],
    },
    {
        "title": "Mailbox",
        "fields": [
            {"key": "mail_mode", "label": "Mail mode (mailpit / imap)", "env": "QA_MAIL_MODE", "type": "text"},
            {"key": "mailpit_api_url", "label": "Mailpit API URL", "env": "QA_MAILPIT_API_URL", "type": "text"},
            {"key": "imap_host", "label": "IMAP host", "env": "QA_IMAP_HOST", "type": "text"},
            {"key": "imap_user", "label": "IMAP user", "env": "QA_IMAP_USER", "type": "text"},
            {"key": "imap_password", "label": "IMAP password", "env": "QA_IMAP_PASSWORD", "type": "password"},
        ],
    },
    {
        "title": "Browser and Captcha",
        "fields": [
            {"key": "captcha_timeout", "label": "Captcha timeout (seconds)", "env": "QA_CAPTCHA_TIMEOUT", "type": "number"},
            {"key": "hcaptcha_test_mode", "label": "hCaptcha test mode (1 / 0)", "env": "QA_HCAPTCHA_TEST_MODE", "type": "text"},
            {"key": "browser_path", "label": "Browser path", "env": "QA_BROWSER_PATH", "type": "text"},
            {"key": "browser_args", "label": "Browser args", "env": "QA_BROWSER_ARGS", "type": "text"},
        ],
    },
    {
        "title": "Report email (SMTP)",
        "fields": [
            {"key": "smtp_host", "label": "SMTP host", "env": None, "type": "text", "placeholder": "smtp.example.com"},
            {"key": "smtp_port", "label": "SMTP port", "env": None, "type": "number", "placeholder": "587"},
            {"key": "smtp_security", "label": "SMTP security", "env": None, "type": "select", "options": SECURITY_OPTIONS, "default": "starttls"},
            {"key": "smtp_user", "label": "SMTP user", "env": None, "type": "text"},
            {"key": "smtp_password", "label": "SMTP password", "env": None, "type": "password"},
            {"key": "smtp_sender", "label": "Sender address", "env": None, "type": "email", "placeholder": "qa@example.com"},
        ],
    },
]

FIELDS = [f for g in GROUPS for f in g["fields"]]


def load(db: Session) -> dict:
    stored = {row.key: row.value for row in db.query(Setting).all()}
    return {f["key"]: stored.get(f["key"], "") for f in FIELDS}


def grouped(db: Session) -> list:
    values = load(db)
    return [
        {
            "title": g["title"],
            "fields": [{**f, "value": values[f["key"]]} for f in g["fields"]],
        }
        for g in GROUPS
    ]


def save(db: Session, form) -> list[str]:
    """Persist the form and return the keys whose value actually changed."""
    changed: list[str] = []
    for f in FIELDS:
        value = str(form.get(f["key"], "")).strip()
        if f["type"] == "password" and not value:
            continue
        row = db.get(Setting, f["key"])
        if row is None:
            db.add(Setting(key=f["key"], value=value))
            if value:
                changed.append(f["key"])
        elif (row.value or "") != value:
            row.value = value
            changed.append(f["key"])
    db.commit()
    return changed


def common_env(db: Session) -> dict:
    values = load(db)
    return {f["env"]: values[f["key"]] for f in FIELDS if f.get("env") and values[f["key"]]}


def smtp_config(db: Session) -> dict:
    values = load(db)
    security = values["smtp_security"] or "starttls"
    if security not in SECURITY_OPTIONS:
        security = "starttls"
    try:
        port = int(values["smtp_port"])
    except ValueError:
        port = DEFAULT_PORTS[security]
    return {
        "host": values["smtp_host"],
        "port": port,
        "security": security,
        "user": values["smtp_user"],
        "password": values["smtp_password"],
        "sender": values["smtp_sender"],
    }