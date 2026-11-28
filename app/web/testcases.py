from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.models import PRIORITIES, ProjectTest, RunResult, TestCase
from app.schemas.pointers import cases as suite_cases
from app.schemas.pointers import group_of, is_pointer
from app.services import activity
from app.services.groups import ensure_group, group_titles
from app.web.templating import templates

router = APIRouter(prefix="/testcases", include_in_schema=False)


def get_case_or_404(db: Session, case_id: int) -> TestCase:
    case = db.get(TestCase, case_id)
    if case is None:
        raise HTTPException(status_code=404, detail="Test case not found")
    return case


def back(message: str, kind: str = "success") -> RedirectResponse:
    return RedirectResponse(f"/testcases?{urlencode({'toast': message, 'toast_type': kind})}", status_code=303)


def validate(title: str, expected: str) -> tuple[dict[str, str], dict[str, str]]:
    errors: dict[str, str] = {}
    title = title.strip()
    expected = expected.strip()
    if not title or len(title) > 200:
        errors["title"] = "Title is required (max 200 characters)."
    if not expected or len(expected) > 255:
        errors["expected"] = "Expected result is required (max 255 characters)."
    return {"title": title, "expected": expected}, errors


def validate_new(
    db: Session, code: str, priority: str, title: str, expected: str
) -> tuple[dict[str, str], dict[str, str]]:
    cleaned, errors = validate(title, expected)
    code = code.strip().upper()
    if not is_pointer(code):
        errors["code"] = "Use the format GROUP-NN, for example LOG-08."
    elif db.scalar(select(TestCase.id).where(TestCase.code == code)) is not None:
        errors["code"] = f"{code} already exists."
    if priority not in PRIORITIES:
        errors["priority"] = "Choose a valid priority."
    return {"code": code, "priority": priority, **cleaned}, errors


def delete_blocker(db: Session, case: TestCase) -> str | None:
    if case.code in suite_cases():
        return f"{case.code} still has a pytest test in tests/suite. Remove the test first, otherwise it is restored on the next startup."
    has_results = db.scalar(select(RunResult.id).where(RunResult.test_case_id == case.id).limit(1))
    if has_results is not None:
        return f"{case.code} has results in past runs and cannot be deleted. Deactivate it instead."
    return None


def render_list(
    request: Request, db: Session, error: str | None = None, status_code: int = 200
) -> HTMLResponse:
    cases = sorted(db.scalars(select(TestCase)).all(), key=lambda case: case.code)
    titles = group_titles(db)
    grouped: dict[str, list[TestCase]] = {code: [] for code in titles}
    for case in cases:
        grouped.setdefault(case.group_code, []).append(case)
    groups = [
        {"code": code, "title": titles.get(code, code), "cases": items}
        for code, items in grouped.items()
        if items
    ]
    stats = {
        "total": len(cases),
        "active": sum(case.is_active for case in cases),
        "p0": sum(case.is_active and case.priority == "P0" for case in cases),
    }
    return templates.TemplateResponse(
        request,
        "testcases.html",
        {"active": "testcases", "groups": groups, "stats": stats, "error": error},
        status_code=status_code,
    )


def render_form(
    request: Request,
    case: TestCase | None,
    values: dict[str, str],
    errors: dict[str, str],
    status_code: int = 200,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "testcases_form.html",
        {
            "active": "testcases",
            "case": case,
            "values": values,
            "errors": errors,
            "priorities": PRIORITIES,
        },
        status_code=status_code,
    )


@router.get("", response_class=HTMLResponse)
def list_testcases(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    return render_list(request, db)


@router.get("/new", response_class=HTMLResponse)
def new_case_form(request: Request) -> HTMLResponse:
    values = {"code": "", "priority": "P1", "title": "", "expected": ""}
    return render_form(request, None, values, {})


@router.post("/new", response_class=HTMLResponse)
def create_case(
    request: Request,
    code: str = Form(""),
    priority: str = Form("P1"),
    title: str = Form(""),
    expected: str = Form(""),
    db: Session = Depends(get_db),
):
    cleaned, errors = validate_new(db, code, priority, title, expected)
    if errors:
        values = {"code": code, "priority": priority, "title": title, "expected": expected}
        return render_form(request, None, values, errors, status_code=422)
    group_code = group_of(cleaned["code"])
    ensure_group(db, group_code)
    case = TestCase(
        code=cleaned["code"],
        group_code=group_code,
        title=cleaned["title"],
        expected=cleaned["expected"],
        priority=cleaned["priority"],
    )
    db.add(case)
    db.commit()
    activity.record(
        request,
        "testcase.created",
        "testcase",
        case.id,
        code=case.code,
        priority=case.priority,
        title=activity.clip(case.title),
    )
    return back(f"{cleaned['code']} added.")


@router.get("/{case_id}/edit", response_class=HTMLResponse)
def edit_case_form(request: Request, case_id: int, db: Session = Depends(get_db)) -> HTMLResponse:
    case = get_case_or_404(db, case_id)
    values = {"title": case.title, "expected": case.expected}
    return render_form(request, case, values, {})


@router.post("/{case_id}/edit", response_class=HTMLResponse)
def update_case(
    request: Request,
    case_id: int,
    title: str = Form(""),
    expected: str = Form(""),
    db: Session = Depends(get_db),
):
    case = get_case_or_404(db, case_id)
    cleaned, errors = validate(title, expected)
    if errors:
        return render_form(request, case, {"title": title, "expected": expected}, errors, status_code=422)
    before = {"title": case.title, "expected": case.expected}
    case.title = cleaned["title"]
    case.expected = cleaned["expected"]
    db.commit()
    detail = activity.changes(before, cleaned)
    if detail:
        activity.record(request, "testcase.updated", "testcase", case.id, code=case.code, **detail)
    return back(f"{case.code} saved.")


@router.post("/{case_id}/toggle")
def toggle_case(request: Request, case_id: int, db: Session = Depends(get_db)) -> RedirectResponse:
    case = get_case_or_404(db, case_id)
    case.is_active = not case.is_active
    db.commit()
    activity.record(
        request, "testcase.toggled", "testcase", case.id, code=case.code, active=bool(case.is_active)
    )
    return back(f"{case.code} {'activated' if case.is_active else 'deactivated'}.")


@router.post("/{case_id}/delete", response_class=HTMLResponse)
def delete_case(request: Request, case_id: int, db: Session = Depends(get_db)):
    case = get_case_or_404(db, case_id)
    error = delete_blocker(db, case)
    if error:
        return render_list(request, db, error=error, status_code=409)
    code = case.code
    title = case.title
    db.execute(delete(ProjectTest).where(ProjectTest.test_case_id == case.id))
    db.delete(case)
    db.commit()
    activity.record(request, "testcase.deleted", "testcase", case_id, code=code, title=activity.clip(title))
    return back(f"{code} deleted.")