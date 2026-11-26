import ast
import re
import time
from collections.abc import Mapping, Set
from dataclasses import dataclass
from pathlib import Path

POINTER_RE = re.compile(r"^[A-Z]{2,6}-\d{2,3}$")
SUITE_DIR = Path(__file__).resolve().parents[2] / "tests" / "suite"
MAIL_CALLS = frozenset({"wait_for_email", "wait_for_token_mail", "verification_mail", "first_link"})
PRIORITIES = ("P0", "P1", "P2", "P3")
DEFAULT_LIVE_FORMS = ("register", "login", "contact")
REFRESH_SECONDS = 2.0


@dataclass(frozen=True)
class Case:
    code: str
    title: str
    expected: str
    priority: str
    feature: str | None
    required: str | None
    mail: bool
    captcha: bool
    prod: bool
    live: str | None
    manual: bool
    path: str


@dataclass(frozen=True)
class Snapshot:
    cases: dict
    duplicates: tuple
    group_feature: dict
    code_feature: dict
    mail: frozenset
    captcha: frozenset
    prod: frozenset
    manual: frozenset
    manual_groups: frozenset
    no_feature_groups: frozenset
    live: dict


def is_pointer(code) -> bool:
    return isinstance(code, str) and bool(POINTER_RE.match(code))


def group_of(code: str) -> str:
    return code.split("-", 1)[0]


def _literal(node):
    try:
        return ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return None


def _call_name(node):
    func = node.func
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return ""


def _marker(function):
    for decorator in function.decorator_list:
        if isinstance(decorator, ast.Call) and _call_name(decorator) == "tid" and decorator.args:
            code = _literal(decorator.args[0])
            if isinstance(code, str):
                options = {keyword.arg: _literal(keyword.value) for keyword in decorator.keywords if keyword.arg}
                return code.strip().upper(), options
    return None


def _humanize(name):
    words = name.removeprefix("test_").replace("_", " ").strip()
    return words[:1].upper() + words[1:]


def _text(value, fallback=""):
    return value.strip() if isinstance(value, str) and value.strip() else fallback


def _read_file(path):
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return []
    found = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        marker = _marker(node)
        if marker is None:
            continue
        code, options = marker
        required = None
        uses_mail = False
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            name = _call_name(child)
            if name == "require" and child.args and required is None:
                value = _literal(child.args[0])
                if isinstance(value, str):
                    required = value
            if name in MAIL_CALLS:
                uses_mail = True
        doc = [line.strip() for line in (ast.get_docstring(node) or "").splitlines() if line.strip()]
        priority = _text(options.get("priority"), "P1").upper()
        feature = options.get("feature")
        live = options.get("live")
        found.append(
            (
                node.lineno,
                Case(
                    code=code,
                    title=_text(options.get("title"), doc[0] if doc else _humanize(node.name)),
                    expected=_text(options.get("expected"), doc[1] if len(doc) > 1 else ""),
                    priority=priority if priority in PRIORITIES else "P1",
                    feature=feature if isinstance(feature, str) and feature else None,
                    required=required,
                    mail=bool(options.get("mail")) or uses_mail,
                    captcha=bool(options.get("captcha")),
                    prod=bool(options.get("prod")),
                    live=live if isinstance(live, str) and live else None,
                    manual=bool(options.get("manual")),
                    path=str(path),
                ),
            )
        )
    found.sort(key=lambda item: item[0])
    return [case for _, case in found]


def _scan():
    cases = {}
    duplicates = []
    for path in sorted(SUITE_DIR.rglob("test_*.py")):
        for case in _read_file(path):
            if case.code in cases:
                duplicates.append(case.code)
            else:
                cases[case.code] = case
    return cases, duplicates


def _build(cases, duplicates):
    group_feature = {}
    groups = {}
    live = {form: set() for form in DEFAULT_LIVE_FORMS}
    for case in cases.values():
        group = group_of(case.code)
        groups.setdefault(group, []).append(case)
        if case.required and group not in group_feature:
            group_feature[group] = case.required
        if case.live:
            live.setdefault(case.live, set()).add(case.code)
    return Snapshot(
        cases=cases,
        duplicates=tuple(duplicates),
        group_feature=group_feature,
        code_feature={case.code: case.feature for case in cases.values() if case.feature},
        mail=frozenset(case.code for case in cases.values() if case.mail),
        captcha=frozenset(case.code for case in cases.values() if case.captcha),
        prod=frozenset(case.code for case in cases.values() if case.prod),
        manual=frozenset(case.code for case in cases.values() if case.manual),
        manual_groups=frozenset(group for group, items in groups.items() if all(item.manual for item in items)),
        no_feature_groups=frozenset(group for group in groups if group not in group_feature),
        live={form: frozenset(codes) for form, codes in live.items()},
    )


def _signature():
    items = []
    for path in sorted(SUITE_DIR.rglob("test_*.py")):
        try:
            items.append((str(path), path.stat().st_mtime_ns))
        except OSError:
            continue
    return tuple(items)


_state = {"signature": None, "checked": 0.0, "snapshot": None}


def snapshot() -> Snapshot:
    now = time.monotonic()
    if _state["snapshot"] is not None and now - _state["checked"] < REFRESH_SECONDS:
        return _state["snapshot"]
    signature = _signature()
    if _state["snapshot"] is None or signature != _state["signature"]:
        _state["snapshot"] = _build(*_scan())
        _state["signature"] = signature
    _state["checked"] = now
    return _state["snapshot"]


class _SetView(Set):
    def __init__(self, pick):
        self._pick = pick

    def __contains__(self, item):
        return item in self._pick()

    def __iter__(self):
        return iter(self._pick())

    def __len__(self):
        return len(self._pick())

    @classmethod
    def _from_iterable(cls, iterable):
        return frozenset(iterable)

    def __repr__(self):
        return f"{sorted(self._pick())!r}"


class _MapView(Mapping):
    def __init__(self, pick):
        self._pick = pick

    def __getitem__(self, key):
        return self._pick()[key]

    def __iter__(self):
        return iter(self._pick())

    def __len__(self):
        return len(self._pick())

    def __repr__(self):
        return f"{dict(self._pick())!r}"


GROUP_FEATURE = _MapView(lambda: snapshot().group_feature)
CODE_FEATURE = _MapView(lambda: snapshot().code_feature)
CAPTCHA_FEATURE_POINTERS = _SetView(lambda: snapshot().captcha)
MAIL_POINTERS = _SetView(lambda: snapshot().mail)
PRODUCTION_ALLOWED = _SetView(lambda: snapshot().prod)
MANUAL_CODES = _SetView(lambda: snapshot().manual)
MANUAL_GROUPS = _SetView(lambda: snapshot().manual_groups)
GROUPS_WITHOUT_FEATURE = _SetView(lambda: snapshot().no_feature_groups)
LIVE_CAPTCHA_SUBMITS = _MapView(lambda: snapshot().live)
LIVE_CAPTCHA_GROUPS: dict[str, frozenset] = {}


def cases() -> dict[str, Case]:
    return snapshot().cases


def case(code: str) -> Case | None:
    return snapshot().cases.get(code)


def feature_for(code: str) -> str | None:
    return CODE_FEATURE.get(code) or GROUP_FEATURE.get(group_of(code))


def is_manual(code: str) -> bool:
    found = snapshot().cases.get(code)
    return bool(found and found.manual)


def audit(codes: list[str]) -> dict[str, list[str]]:
    known = set(codes)
    registry = snapshot()
    problems: dict[str, list[str]] = {}
    bad = sorted({code for code in [*codes, *registry.cases] if not is_pointer(code)})
    if bad:
        problems["bad_format"] = bad
    if registry.duplicates:
        problems["duplicate_test_id"] = sorted(set(registry.duplicates))
    without_test = sorted(known - set(registry.cases))
    if without_test:
        problems["code_without_test"] = without_test
    not_in_db = sorted(set(registry.cases) - known)
    if not_in_db:
        problems["test_not_in_db"] = not_in_db
    return problems


def main() -> int:
    from sqlalchemy import select

    from app.core.db import SessionLocal
    from app.models import TestCase

    with SessionLocal() as db:
        codes = list(db.scalars(select(TestCase.code).order_by(TestCase.id)))
    problems = audit(codes)
    print(f"{len(codes)} test cases in DB, {len(cases())} tests in suite")
    if not problems:
        print("OK: suite matches the database")
        return 0
    for kind, items in problems.items():
        print(f"- {kind}: {', '.join(items)}")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())