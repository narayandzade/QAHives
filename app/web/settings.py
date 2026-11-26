from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from app.core.db import get_db
from app.services import activity
from app.services import settings as settings_service
from app.web.templating import templates

router = APIRouter()


@router.get("/settings")
def settings_page(request: Request, db: Session = Depends(get_db)):
    return templates.TemplateResponse(
        request,
        "settings.html",
        {"groups": settings_service.grouped(db), "active": "settings"},
    )


@router.post("/settings")
async def save_settings(request: Request, db: Session = Depends(get_db)):
    form = await request.form()
    changed = settings_service.save(db, form)
    if changed:
        await run_in_threadpool(
            activity.record, request, "settings.updated", "settings", fields=", ".join(sorted(changed))
        )
    query = urlencode({"toast": "Settings saved.", "toast_type": "success"})
    return RedirectResponse(f"/settings?{query}", status_code=303)