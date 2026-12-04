import json
import os
import re
import urllib.request

from dotenv import dotenv_values

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
ANTHROPIC_DEFAULT_MODEL = "claude-sonnet-5-5"
OPENAI_DEFAULT_MODEL = "gpt-4o-mini"
TIMEOUT = 90
MAX_ITEMS = 8
MAX_TEXT = 400
MAX_STEP = 240
MAX_STEPS = 4
MAX_FINDINGS = 12
MAX_CODE_FILE = 4500
MAX_CODE_TOTAL = 36000
LABELS = {"anthropic": "Claude", "openai": "OpenAI"}
AREAS = {"registration": "REG", "email": "MAIL", "payment": "PAY", "other": "AI"}

SYSTEM_PROMPT = (
    "You are a Laravel 12 troubleshooting assistant helping a server administrator. "
    "You receive findings from a read-only scan of a live site. For each finding, write a short plain-English "
    "explanation of the likely cause and 2 to 4 concrete manual steps, in the order to try them. "
    "Never suggest deleting data, wiping or resetting databases, force flags, chmod 777, piping downloads into a shell, "
    "or editing anything outside the site folder. Prefer the smallest safe change. Never repeat secrets. "
    "Reply with JSON only, no markdown, in this shape: "
    '{"items": {"<id>": {"summary": "...", "steps": ["..."]}}}'
)

ANALYZE_PROMPT = (
    "You are a senior Laravel 12 code reviewer helping a server administrator. "
    "You receive redacted source files of a live site and the issues a rule scanner already found. "
    "Find additional SERIOUS issues only. Focus on the registration and email flow: is the mail really sent, "
    "verification link routes, queued mail without a worker, broken or missing email templates, wrong sender. "
    "Focus on the payment gateway flow: order amount trusted from the client, success redirect marking orders paid "
    "without server-side verification, missing webhook signature check, no idempotency so callbacks run twice, "
    "hardcoded keys, swallowed exceptions, callbacks blocked by CSRF. "
    "Also report other serious bugs or security holes that you can point to directly in the given code. "
    "Skip style, naming and minor remarks. Never report something you cannot point to in a given file. "
    "Never suggest deleting data, wiping or resetting databases, force flags, chmod 777, piping downloads into a shell, "
    "or editing anything outside the site folder. Never repeat secrets. "
    "Reply with JSON only, no markdown, in this shape: "
    '{"findings": [{"severity": "error|warn", "area": "registration|email|payment|other", '
    '"title": "...", "file": "path from the given files", "detail": "...", "fix": "..."}]}'
)

EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
IPV4 = re.compile(r"\b\d{1,3}(?:\.\d{1,3}){3}\b")
BASE64_KEY = re.compile(r"base64:[A-Za-z0-9+/=]+")
KEY_LIKE = re.compile(r"\b(?:sk|pk|rk|rzp)_(?:live|test)_[A-Za-z0-9]+")
SECRET_PAIR = re.compile(r"(?i)(password|passwd|secret|token|api[_-]?key|authorization)(\"?\s*[:=]\s*\"?)[^\s\"',;&)]+")
LONG_TOKEN = re.compile(r"\b[A-Za-z0-9_\-]{40,}\b")
UNSAFE = re.compile(
    r"rm\s+-rf|chmod\s+(?:-R\s+)?777|drop\s+(?:table|database)|truncate\s+table|git\s+reset\s+--hard|mkfs|dd\s+if="
    r"|>\s*/dev/|(?:curl|wget)[^|]*\|\s*(?:ba)?sh|--force|migrate:fresh|migrate:reset|db:wipe",
    re.IGNORECASE,
)

HINTS = (
    (
        re.compile(r"Failed to open stream.*vendor/composer", re.IGNORECASE),
        "The autoloader points to a file that no longer exists. Run composer dump-autoload -o in the site folder as the site's user, or restore the missing file.",
    ),
    (
        re.compile(r"View \[[^\]]+\] not found", re.IGNORECASE),
        "The Blade view file is missing or named differently. Check resources/views for that path.",
    ),
    (
        re.compile(r"foreach\(\) argument must be of type array\|object", re.IGNORECASE),
        "A variable is null where a list is expected. Check the file and line named in the entry.",
    ),
    (
        re.compile(r"Class [\"'\\\w]+ not found", re.IGNORECASE),
        "A class file is missing or not autoloaded. Run composer dump-autoload -o as the site's user.",
    ),
    (
        re.compile(r"SQLSTATE", re.IGNORECASE),
        "Database error. Check the DB_ values in .env and that the migrations ran.",
    ),
    (
        re.compile(r"Permission denied|failed to open stream: Permission", re.IGNORECASE),
        "A file or folder is not writable by the site's user. Check ownership of storage and bootstrap/cache.",
    ),
)

RULE_STEPS = {
    "APP_KEY": [
        "Open a terminal in the site folder as the site's user.",
        "Run php artisan key:generate once, then php artisan config:clear.",
        "Do not run it again on a live site: it invalidates existing sessions and encrypted data.",
    ],
    "APP_URL": [
        "Open the site's .env file.",
        "Set APP_URL to the public address, for example https://example.com.",
        "Run php artisan config:clear.",
    ],
    "MAIL_MAILER": [
        "Open the site's .env file.",
        "Set MAIL_MAILER=smtp and fill MAIL_HOST, MAIL_PORT, MAIL_USERNAME and MAIL_PASSWORD.",
        "Run php artisan config:clear and send a test mail.",
    ],
    "MAIL_HOST": ["Set MAIL_HOST in .env to your SMTP server.", "Run php artisan config:clear."],
    "MAIL_PORT": ["Set MAIL_PORT in .env, usually 587 or 465.", "Run php artisan config:clear."],
    "MAIL_FROM_ADDRESS": ["Set MAIL_FROM_ADDRESS in .env to a real sender address.", "Run php artisan config:clear."],
    "ENV": ["Create a .env file in the Laravel root, for example by copying .env.example.", "Fill APP_KEY, APP_URL and the database values."],
    "LINKS": ["Replace href=\"/page\" style links with url('/page') or route() helpers.", "Use asset() for files in public."],
    "FAVICON": ["Copy favicon.ico into the public folder, or add a link rel=\"icon\" tag to the main layout."],
    "MAIL_VIEWS": ["Compare resources/views/vendor/mail with the Laravel 12 originals.", "Republish with php artisan vendor:publish --tag=laravel-mail only after a backup."],
    "PATH": ["Check that the project folder still exists and contains artisan."],
}


def settings(env_file):
    values = dotenv_values(env_file)

    def read(key, default=""):
        return (values.get(key) or os.environ.get(key) or default).strip()

    return {
        "enabled": read("DOCTOR_AI", "true").lower() not in ("false", "0", "off", "no"),
        "anthropic_key": read("ANTHROPIC_API_KEY"),
        "openai_key": read("OPENAI_API_KEY"),
        "anthropic_model": read("DOCTOR_AI_ANTHROPIC_MODEL", ANTHROPIC_DEFAULT_MODEL),
        "openai_model": read("DOCTOR_AI_OPENAI_MODEL", OPENAI_DEFAULT_MODEL),
    }


def providers(env_file):
    config = settings(env_file)
    if not config["enabled"]:
        return []
    order = []
    if config["anthropic_key"]:
        order.append("anthropic")
    if config["openai_key"]:
        order.append("openai")
    return order


def active_provider(env_file):
    order = providers(env_file)
    return order[0] if order else "rules"


def redact(text):
    text = BASE64_KEY.sub("[key]", text or "")
    text = EMAIL.sub("[email]", text)
    text = SECRET_PAIR.sub(lambda m: f"{m.group(1)}{m.group(2)}[hidden]", text)
    text = LONG_TOKEN.sub("[token]", text)
    text = IPV4.sub("[ip]", text)
    return text[:MAX_TEXT]


def redact_code(text, limit):
    text = KEY_LIKE.sub("[key]", text or "")
    text = BASE64_KEY.sub("[key]", text)
    text = EMAIL.sub("[email]", text)
    text = SECRET_PAIR.sub(lambda m: f"{m.group(1)}{m.group(2)}[hidden]", text)
    text = LONG_TOKEN.sub("[token]", text)
    return text[:limit]


def hint_for(message):
    for pattern, text in HINTS:
        if pattern.search(message):
            return text
    return "Fix the cause shown in this entry."


def post_json(url, headers, payload):
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8"))


def call_anthropic(config, prompt, system=SYSTEM_PROMPT, max_tokens=1800):
    data = post_json(
        ANTHROPIC_URL,
        {"x-api-key": config["anthropic_key"], "anthropic-version": "2023-06-01"},
        {
            "model": config["anthropic_model"],
            "max_tokens": max_tokens,
            "system": system,
            "messages": [{"role": "user", "content": prompt}],
        },
    )
    return "".join(block.get("text", "") for block in data.get("content", []) if block.get("type") == "text")


def call_openai(config, prompt, system=SYSTEM_PROMPT):
    data = post_json(
        OPENAI_URL,
        {"Authorization": f"Bearer {config['openai_key']}"},
        {
            "model": config["openai_model"],
            "temperature": 0.2,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        },
    )
    return data["choices"][0]["message"]["content"]


def build_prompt(items, version):
    payload = [
        {
            "id": item["id"],
            "code": item["code"],
            "level": item["level"],
            "title": redact(item["title"]),
            "detail": redact(item["detail"]),
        }
        for item in items
    ]
    return (
        f"Laravel version: {version}\n"
        f"Findings: {json.dumps(payload, ensure_ascii=False)}\n"
        'Reply with JSON only: {"items": {"<id>": {"summary": "...", "steps": ["..."]}}}'
    )


def parse_items(raw, allowed):
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The reply had no JSON.")
    data = json.loads(raw[start : end + 1])
    items = data.get("items") if isinstance(data, dict) else None
    if not isinstance(items, dict):
        raise ValueError("The reply had no items.")
    clean = {}
    for key, value in items.items():
        if key not in allowed or not isinstance(value, dict):
            continue
        summary = str(value.get("summary", "")).strip()[:MAX_TEXT]
        raw_steps = value.get("steps")
        raw_steps = raw_steps if isinstance(raw_steps, list) else []
        steps = [
            step.strip()[:MAX_STEP]
            for step in raw_steps
            if isinstance(step, str) and step.strip() and not UNSAFE.search(step)
        ][:MAX_STEPS]
        if summary or steps:
            clean[key] = {"summary": summary, "steps": steps}
    if not clean:
        raise ValueError("The reply had no usable items.")
    return clean


def rule_item(item):
    if item["code"] == "LOG":
        summary = hint_for(item["detail"])
        steps = [
            "Open the file and line named in the log entry.",
            "Fix the cause, then run php artisan optimize:clear as the site's user.",
            "Reload the page that failed and check storage/logs for new entries.",
        ]
        return {"summary": summary, "steps": steps}
    steps = RULE_STEPS.get(item["code"]) or ([item["fix"]] if item["fix"] else [])
    return {"summary": item["fix"] or item["title"], "steps": steps}


def explain(env_file, findings, version):
    items = list(findings)[:MAX_ITEMS]
    allowed = {item["id"] for item in items}
    order = providers(env_file)
    config = settings(env_file)
    failures = []
    if items and order:
        prompt = build_prompt(items, version)
        for name in order:
            try:
                raw = call_anthropic(config, prompt) if name == "anthropic" else call_openai(config, prompt)
                result = parse_items(raw, allowed)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
                failures.append(f"{LABELS[name]} failed: {str(error)[:80]}")
                continue
            for item in items:
                result.setdefault(item["id"], rule_item(item))
            return {"provider": name, "note": "; ".join(failures), "items": result}
    return {
        "provider": "rules",
        "note": "; ".join(failures),
        "items": {item["id"]: rule_item(item) for item in items},
    }


def static_row(item):
    return {
        "level": item["level"],
        "area": item["area"],
        "code": item["code"],
        "title": item["title"],
        "detail": item["detail"],
        "fix": item["fix"],
        "file": item["file"],
        "source": "rules",
    }


def build_analysis_prompt(static, files, version):
    known = [{"code": item["code"], "title": redact(item["title"])} for item in static]
    parts = []
    used = 0
    for rel, text in files:
        chunk = redact_code(text, MAX_CODE_FILE)
        if used + len(chunk) > MAX_CODE_TOTAL:
            break
        used += len(chunk)
        parts.append(f"=== {rel} ===\n{chunk}")
    allowed = [rel for rel, _ in files[: len(parts)]]
    prompt = (
        f"Laravel version: {version}\n"
        f"Already found: {json.dumps(known, ensure_ascii=False)}\n"
        f"Files: {json.dumps(allowed)}\n\n"
        + "\n\n".join(parts)
        + '\n\nReply with JSON only: {"findings": [{"severity": "error|warn", "area": "registration|email|payment|other", '
        '"title": "...", "file": "...", "detail": "...", "fix": "..."}]}'
    )
    return prompt, set(allowed)


def parse_findings(raw, allowed):
    start = raw.find("{")
    end = raw.rfind("}")
    if start < 0 or end <= start:
        raise ValueError("The reply had no JSON.")
    data = json.loads(raw[start : end + 1])
    entries = data.get("findings") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ValueError("The reply had no findings.")
    rows = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("title", "")).strip()[:MAX_TEXT]
        if not title:
            continue
        level = "error" if str(entry.get("severity", "")).lower() == "error" else "warn"
        area = AREAS.get(str(entry.get("area", "")).lower(), "AI")
        file = str(entry.get("file", "")).strip()
        fix = str(entry.get("fix", "")).strip()[:MAX_STEP]
        rows.append({
            "level": level,
            "area": area,
            "code": "AI",
            "title": title,
            "detail": str(entry.get("detail", "")).strip()[:MAX_TEXT],
            "fix": "" if UNSAFE.search(fix) else fix,
            "file": file if file in allowed else "",
            "source": "ai",
        })
        if len(rows) >= MAX_FINDINGS:
            break
    return rows


def analyze(env_file, static, files, version):
    rows = [static_row(item) for item in static]
    order = providers(env_file)
    config = settings(env_file)
    failures = []
    if order and files:
        prompt, allowed = build_analysis_prompt(static, files, version)
        for name in order:
            try:
                if name == "anthropic":
                    raw = call_anthropic(config, prompt, ANALYZE_PROMPT, 2500)
                else:
                    raw = call_openai(config, prompt, ANALYZE_PROMPT)
                found = parse_findings(raw, allowed)
            except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
                failures.append(f"{LABELS[name]} failed: {str(error)[:80]}")
                continue
            return {"provider": name, "note": "; ".join(failures), "items": rows + found}
    return {"provider": "rules", "note": "; ".join(failures), "items": rows}