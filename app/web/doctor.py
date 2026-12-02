from pathlib import Path

from dotenv import dotenv_values
from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.responses import RedirectResponse

from app.services import doctor
from app.web.templating import templates

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


def require_enabled() -> None:
    enabled = dotenv_values(ENV_FILE).get("DOCTOR_ENABLED") or ""
    if enabled.lower() != "true":
        raise HTTPException(status_code=404)


router = APIRouter(prefix="/doctor", dependencies=[Depends(require_enabled)])


def render(request: Request, context: dict):
    return templates.TemplateResponse(
        request,
        "doctor.html",
        {"active": "doctor", "reports": doctor.list_reports(), "sites": doctor.load_sites(), **context},
    )


@router.get("")
def doctor_home(request: Request):
    return render(request, {"scans": None, "selected": []})


@router.post("/scan")
def doctor_scan(request: Request, sites: list[str] = Form([])):
    all_sites = doctor.load_sites()
    chosen = [s for s in all_sites if s["name"] in sites]
    scans = [doctor.scan(s, all_sites) for s in chosen]
    return render(request, {"scans": scans, "selected": sites})


@router.post("/apply")
def doctor_apply(fix: list[str] = Form([])):
    rid = doctor.apply(fix, doctor.load_sites())
    if rid is None:
        return RedirectResponse("/doctor", status_code=303)
    return RedirectResponse(f"/doctor/reports/{rid}", status_code=303)


@router.get("/reports/{rid}")
def doctor_report(request: Request, rid: str):
    report = doctor.load_report(rid)
    if report is None:
        raise HTTPException(status_code=404)
    return templates.TemplateResponse(
        request, "doctor_report.html", {"active": "doctor", "report": report}
    )


@router.post("/reports/{rid}/rollback")
def doctor_rollback(rid: str):
    if doctor.rollback(rid) is None:
        raise HTTPException(status_code=404)
    return RedirectResponse(f"/doctor/reports/{rid}", status_code=303)