import re
from urllib.parse import urlparse

OPEN_FORM = re.compile(r"<form\b(?:\{\{.*?\}\}|\{!!.*?!!\}|\{(?![{!])|[^>{])*?>", re.S | re.I)
CLOSE_FORM = re.compile(r"</form>", re.I)
PROTECTED_BLOCKS = re.compile(
    r"<script\b.*?</script>|<template\b.*?</template>|@verbatim.*?@endverbatim|\{\{--.*?--\}\}|<!--.*?-->",
    re.S | re.I,
)
POST_METHOD = re.compile(r"""method\s*=\s*["']post["']""", re.I)
ACTION_ATTR = re.compile(r"""action\s*=\s*["']([^"']+)["']""", re.I)
CSRF_TOKEN = re.compile(r"""@csrf|csrf_field\s*\(|csrf_token\s*\(|name\s*=\s*["']_token["']""", re.I)
SESSION_COOKIE_LITERAL = re.compile(r"""(['"]cookie['"]\s*=>\s*)(['"][^'"]*['"])(\s*,)""")
SESSION_PATH_LITERAL = re.compile(r"""(['"]path['"]\s*=>\s*)(['"][^'"]*['"])(\s*,)""")


def set_env(text: str, key: str, value: str) -> str:
    pattern = re.compile(rf"^{re.escape(key)}=.*$", re.M)
    line = f"{key}={value}"
    if pattern.search(text):
        return pattern.sub(lambda _: line, text, count=1)
    if text and not text.endswith("\n"):
        text += "\n"
    return text + line + "\n"


def env_session_config(text: str) -> str:
    text = SESSION_COOKIE_LITERAL.sub(
        lambda m: f"{m.group(1)}env('SESSION_COOKIE', {m.group(2)}){m.group(3)}", text
    )
    return SESSION_PATH_LITERAL.sub(
        lambda m: f"{m.group(1)}env('SESSION_PATH', {m.group(2)}){m.group(3)}", text
    )


def add_csrf(text: str, host: str) -> str:
    blocked = [(m.start(), m.end()) for m in PROTECTED_BLOCKS.finditer(text)]
    points = []
    for match in OPEN_FORM.finditer(text):
        if any(start <= match.start() < end for start, end in blocked):
            continue
        opening = match.group(0)
        if not POST_METHOD.search(opening):
            continue
        close = CLOSE_FORM.search(text, match.end())
        body = text[match.end(): close.start() if close else len(text)]
        if CSRF_TOKEN.search(body):
            continue
        action = ACTION_ATTR.search(opening)
        if action and urlparse(action.group(1)).netloc not in ("", host):
            continue
        points.append(match.end())
    for index in reversed(points):
        text = text[:index] + "\n@csrf" + text[index:]
    return text


def add_bootstrap_pagination(text: str) -> str:
    if "useBootstrap" in text:
        return text
    boot = re.search(r"public function boot\s*\(\s*\)(?:\s*:\s*void)?\s*\{", text)
    if not boot:
        return text
    text = text[: boot.end()] + "\n        Paginator::useBootstrapFive();" + text[boot.end():]
    if "Illuminate\\Pagination\\Paginator" not in text:
        first = re.search(r"^use\s", text, re.M)
        if first:
            text = text[: first.start()] + "use Illuminate\\Pagination\\Paginator;\n" + text[first.start():]
        else:
            ns = re.search(r"^namespace\s+[^;]+;", text, re.M)
            if ns:
                text = text[: ns.end()] + "\n\nuse Illuminate\\Pagination\\Paginator;" + text[ns.end():]
    return text