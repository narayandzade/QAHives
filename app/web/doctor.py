from pathlib import Path

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.services import activity, doctor
from app.web.templating import templates

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def require_enabled() -> None:
    enabled = dotenv_values(ENV_FILE).get("DOCTOR_ENABLED") or ""
    if enabled.lower() != "true":
        raise HTTPException(status_code=404)


def require_admin(request: Request) -> None:
    user = getattr(request.state, "user", None)
    if user is None:
        raise HTTPException(status_code=401, detail="Authentication required.")
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Administrator access required.")


router = APIRouter(prefix="/doctor", dependencies=[Depends(require_enabled), Depends(require_admin)])


def go(request: Request, path: str) -> RedirectResponse:
    return RedirectResponse(f"{request.scope.get('root_path', '')}{path}", status_code=303)


def render(request: Request, context: dict):
    base = {
        "active": "doctor",
        "reports": doctor.list_reports(),
        "sites": doctor.load_sites(),
        "scans": None,
        "selected": [],
        "preview": None,
        "fixes": [],
    }
    return templates.TemplateResponse(request, "doctor.html", {**base, **context})


@router.get("")
def doctor_home(request: Request):
    return render(request, {})


@router.post("/scan")
def doctor_scan(request: Request, sites: list[str] = Form([])):
    all_sites = doctor.load_sites()
    chosen = [s for s in all_sites if s["name"] in sites]
    scans = [doctor.scan(s, all_sites) for s in chosen]
    activity.record(
        request,
        "doctor.scanned",
        "doctor",
        sites=", ".join(s["name"] for s in chosen) or "none",
        errors=sum(doctor.counts(scan)["error"] for scan in scans),
        warnings=sum(doctor.counts(scan)["warn"] for scan in scans),
    )
    return render(request, {"scans": scans, "selected": sites})


@router.post("/preview")
def doctor_preview(request: Request, fix: list[str] = Form([])):
    if not fix:
        return go(request, "/doctor")
    return render(request, {"preview": doctor.preview(fix, doctor.load_sites()), "fixes": fix})


@router.post("/apply")
def doctor_apply(request: Request, fix: list[str] = Form([])):
    rid = doctor.apply(fix, doctor.load_sites())
    if rid is None:
        return go(request, "/doctor")
    report = doctor.load_report(rid) or {}
    actions = [a for a in report.get("actions", []) if a.get("code") != "CACHE"]
    activity.record(
        request,
        "doctor.applied",
        "doctor",
        report=rid,
        selected=len(fix),
        applied=sum(1 for a in actions if a.get("status") == "applied"),
        failed=sum(1 for a in actions if a.get("status") == "failed"),
    )
    return go(request, f"/doctor/reports/{rid}")


@router.get("/reports/{rid}")
def doctor_report(request: Request, rid: str):
    report = doctor.load_report(rid)
    if report is None:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        request, "doctor_report.html", {"active": "doctor", "report": report}
    )


@router.post("/reports/{rid}/rollback")
def doctor_rollback(request: Request, rid: str):
    report = doctor.rollback(rid)
    if report is None:
        raise HTTPException(status_code=404)
    results = report.get("rollback", [])
    activity.record(
        request,
        "doctor.rolled_back",
        "doctor",
        report=rid,
        restored=sum(1 for r in results if r.get("status") == "restored"),
        skipped=sum(1 for r in results if r.get("status") == "skipped"),
        failed=sum(1 for r in results if r.get("status") == "failed"),
    )
    return go(request, f"/doctor/reports/{rid}")