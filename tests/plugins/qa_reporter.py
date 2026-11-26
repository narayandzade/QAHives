import base64
import json
import os
import re
import time
from pathlib import Path

import pytest

TIDS: dict[str, str | None] = {}

MAX_LENGTH = 1600
CUT = re.compile(
    r"^(assert\b|\+\s+where\b|\+\s+and\b|Call log:|Omitting\b|Use -v\b|Full diff:|At index\b|Left contains|Right contains)"
)
HEADER = re.compile(r"^([\w.]+(?:Error|Exception|Failed|Timeout))(?::\s*(.*))?$")
VERBS = {
    "click": "click",
    "dblclick": "double-click",
    "fill": "type into",
    "press": "press a key in",
    "check": "tick",
    "uncheck": "untick",
    "select_option": "select an option in",
    "hover": "hover over",
    "scroll_into_view_if_needed": "scroll to",
    "inner_text": "read the text of",
}


def seconds_of(milliseconds: str) -> str:
    return f"{int(milliseconds) / 1000:g}s"


def locator_of(text: str) -> str | None:
    match = re.search(r"^\s*-?\s*waiting for (.+?)\s*$", text, re.MULTILINE)
    if not match or match.group(1).startswith("navigation"):
        return None
    raw = re.sub(r"\s+to be \w+$", "", match.group(1))
    inner = re.match(r"""locator\((["'])(.*)\1\)""", raw)
    return (inner.group(2) if inner else raw)[:120]


def timeout_sentence(text: str) -> str:
    head = re.search(r"(?:(?:Page|Locator|Frame)\.)?(\w+): Timeout (\d+)ms exceeded", text)
    action = head.group(1) if head else ""
    seconds = seconds_of(head.group(2)) if head else "the allowed time"
    target = locator_of(text)
    url = re.search(r'navigating to "(.+?)"', text)
    if action == "goto":
        return f"The page {url.group(1)} did not finish loading within {seconds}." if url else f"A page did not finish loading within {seconds}."
    if action == "expect_navigation":
        return f"No page navigation happened within {seconds} after the click or submit."
    if action in ("wait_for_url", "wait_for_load_state"):
        return f"The browser did not move to the expected page or finish loading within {seconds}."
    if action == "wait_for_function":
        return f"A condition the test was waiting for did not become true within {seconds} (for example a success message or a solved captcha)."
    if action == "wait_for_selector":
        return f"The element {target or 'the test was waiting for'} did not appear on the page within {seconds}."
    if target:
        return (
            f"Could not {VERBS.get(action, action)} the element {target} within {seconds}: "
            "it was not found, not visible, or blocked by another element."
        )
    return f"The step '{action or 'unknown'}' timed out after {seconds}."


def expectation_sentence(match: re.Match, text: str) -> str:
    target = locator_of(text)
    if match.group(1) == "Page":
        subject = "the page"
    else:
        subject = f"the element {target}" if target else "the element"
    sentence = f"Expected {subject} {match.group(2)}"
    actual = re.search(r"^Actual value:\s*(.+)$", text, re.MULTILINE)
    if not actual:
        return sentence + "."
    value = actual.group(1).strip()
    if value in ("None", "null") or "not found" in value:
        return sentence + ", but the element was not found on the page."
    return sentence + f", but the actual value was {value}."


def bare_assert_sentence(line: str) -> str:
    expression = re.sub(r"^assert\s+", "", line).strip()
    equal = re.match(r"^(.+?) == (.+)$", expression)
    if equal:
        return f"Expected {equal.group(2)[:120]} but found {equal.group(1)[:120]}."
    return f"A check failed: {expression[:200]}."


def trim(lines: list[str], collapse: bool) -> str:
    kept = []
    for line in lines:
        if CUT.match(line.strip()):
            break
        kept.append(" ".join(line.split()) if collapse else line.rstrip())
    return "\n".join(item for item in kept if item.strip()).strip()


def plain_error(raw: str) -> str:
    source = raw.splitlines()
    marked = [re.sub(r"^E\s+", "", line) for line in source if re.match(r"^E\s", line)]
    body = marked or [line for line in source if line.strip()]
    if not body:
        return "The check failed without a message."

    header = HEADER.match(body[0]) if marked else None
    cls = header.group(1) if header else ""
    lines = ([header.group(2)] if header and header.group(2) else []) + body[1:] if header else body
    short = cls.split(".")[-1]
    whole = "\n".join(lines)

    if "CONSOLE_ERRORS" in whole:
        return trim(lines, collapse=False)[:MAX_LENGTH]

    network = re.search(r"net::(ERR_\w+)", whole)
    if network:
        url = re.search(r"at (https?://\S+)", whole) or re.search(r'navigating to "(.+?)"', whole)
        place = url.group(1) if url else "the page"
        return f"The page {place} could not be reached ({network.group(1)})."

    if short == "TimeoutError" or (short != "AssertionError" and re.search(r"Timeout \d+ms exceeded", whole)):
        return timeout_sentence(whole)

    expectation = re.match(r"^(Locator|Page|APIResponse) expected (.+)$", lines[0]) if lines else None
    if expectation:
        return expectation_sentence(expectation, whole)

    if short in ("AssertionError", "Failed", ""):
        message = trim(lines, collapse=True)
        if message:
            return message[:MAX_LENGTH]
        if lines and lines[0].startswith("assert "):
            return bare_assert_sentence(lines[0])
        return "The check failed without a message."

    detail = " ".join(whole.split())[:300]
    return (
        f"The test stopped with an unexpected {short}: {detail}. "
        "This points to a problem in the test setup, not a confirmed defect on the site."
    )


def run_dir() -> Path | None:
    value = os.environ.get("QA_RUN_DIR")
    return Path(value) if value else None


def write_line(name: str, record: dict) -> None:
    directory = run_dir()
    if directory is None:
        return
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / name).open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(record) + "\n")


def browser_of(nodeid: str) -> str:
    match = re.search(r"\[(chromium|firefox|webkit)\]", nodeid)
    return match.group(1) if match else "chromium"


def write_url(live: Path, url: str) -> None:
    if not url or url.startswith("about:"):
        return
    try:
        temp = live / "url.tmp"
        temp.write_text(url, encoding="utf-8")
        os.replace(temp, live / "url.txt")
    except Exception:
        pass


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(items):
    for item in items:
        marker = item.get_closest_marker("tid")
        TIDS[item.nodeid] = marker.args[0] if marker else None


def pytest_runtest_setup(item):
    write_line("events.jsonl", {"type": "start", "tid": TIDS.get(item.nodeid), "node": item.nodeid, "at": time.time()})


def pytest_runtest_logreport(report):
    finished = report.when == "call" or (report.when == "setup" and not report.passed)
    tid = TIDS.get(report.nodeid)
    if not finished or tid is None:
        return
    if report.passed:
        outcome = "passed"
    elif report.skipped:
        outcome = "skipped"
    else:
        outcome = "failed" if report.when == "call" else "error"
    error = None
    if report.skipped and isinstance(report.longrepr, tuple):
        error = str(report.longrepr[2])
    elif report.failed:
        error = plain_error(report.longreprtext)
    write_line(
        "results.jsonl",
        {
            "tid": tid,
            "node": report.nodeid,
            "browser": browser_of(report.nodeid),
            "outcome": outcome,
            "duration_ms": int(report.duration * 1000),
            "error": error,
        },
    )
    write_line("events.jsonl", {"type": "end", "tid": tid, "node": report.nodeid, "at": time.time()})


@pytest.fixture(autouse=True)
def qa_live(request):
    directory = run_dir()
    if directory is None or "page" not in request.fixturenames:
        yield
        return

    page = request.getfixturevalue("page")
    live = directory / "live"
    live.mkdir(parents=True, exist_ok=True)
    frame_path = live / "latest.jpg"
    temp_path = live / "latest.tmp"
    client = None

    try:
        page.on("framenavigated", lambda frame: write_url(live, frame.url) if frame == page.main_frame else None)
    except Exception:
        pass

    try:
        client = page.context.new_cdp_session(page)

        def on_frame(params):
            temp_path.write_bytes(base64.b64decode(params["data"]))
            os.replace(temp_path, frame_path)
            try:
                client.send("Page.screencastFrameAck", {"sessionId": params["sessionId"]})
            except Exception:
                pass

        client.on("Page.screencastFrame", on_frame)
        client.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 60, "maxWidth": 1280, "maxHeight": 800, "everyNthFrame": 1},
        )
    except Exception:
        client = None

    yield

    write_url(live, page.url)

    if client is not None:
        try:
            client.send("Page.stopScreencast")
        except Exception:
            pass