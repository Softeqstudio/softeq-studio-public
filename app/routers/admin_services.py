"""Services catalogue management."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..activity import log_activity
from ..crud_helpers import OrderIn, apply_order, get_or_404, next_sort_order, unique_slug
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..models import ICON_CHOICES, PUBLISH_STATUSES, AdminUser, Package, Service
from ..templating import render
from ..utils import clean

router = APIRouter(
    prefix="/admin/services", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)
VALID_STATUS = {k for k, _ in PUBLISH_STATUSES}
VALID_ICONS = {k for k, _ in ICON_CHOICES}


def _parse(form) -> dict:
    status = form.get("status")
    icon = form.get("icon")
    return {
        "title": clean(form.get("title"), 120),
        "slug": clean(form.get("slug"), 90),
        "icon": icon if icon in VALID_ICONS else "layers",
        "short_description": clean(form.get("short_description"), 300),
        "description": clean(form.get("description"), 8000, multiline=True),
        "features": clean(form.get("features"), 3000, multiline=True),
        "status": status if status in VALID_STATUS else "draft",
    }


def _form_page(request, db, service, form, errors, status_code=200):
    return render(
        request, "admin/service_form.html", db, status_code=status_code, service=service,
        form=form, errors=errors, icons=ICON_CHOICES, statuses=PUBLISH_STATUSES,
    )


@router.get("")
def services_list(request: Request, db: Session = Depends(get_db)):
    services = db.scalars(select(Service).order_by(Service.sort_order, Service.id)).all()
    return render(request, "admin/services.html", db, services=services)


@router.get("/new")
def service_new(request: Request, db: Session = Depends(get_db)):
    return _form_page(request, db, None, {"status": "published", "icon": "layers"}, [])


@router.post("/new")
async def service_create(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    data = _parse(await request.form())
    if not data["title"]:
        return _form_page(request, db, None, data, ["A service title is required."], 400)
    service = Service(
        **{k: v for k, v in data.items() if k != "slug"},
        slug=unique_slug(db, Service, data["slug"] or data["title"]),
        sort_order=next_sort_order(db, Service),
    )
    db.add(service)
    db.flush()
    log_activity(db, admin, "create", "service", f"Created service '{service.title}'", service.id, request)
    db.commit()
    flash(request, "Service created.")
    return RedirectResponse("/admin/services", status_code=303)


@router.get("/{service_id}/edit")
def service_edit(service_id: int, request: Request, db: Session = Depends(get_db)):
    return _form_page(request, db, get_or_404(db, Service, service_id), {}, [])


@router.post("/{service_id}/edit")
async def service_update(
    service_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    service = get_or_404(db, Service, service_id)
    data = _parse(await request.form())
    if not data["title"]:
        return _form_page(request, db, service, data, ["A service title is required."], 400)
    for key, value in data.items():
        if key != "slug":
            setattr(service, key, value)
    service.slug = unique_slug(db, Service, data["slug"] or data["title"], service.id)
    log_activity(db, admin, "update", "service", f"Updated service '{service.title}'", service.id, request)
    db.commit()
    flash(request, "Service saved.")
    return RedirectResponse("/admin/services", status_code=303)


@router.post("/{service_id}/status")
def service_toggle(
    service_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    service = get_or_404(db, Service, service_id)
    service.status = "draft" if service.status == "published" else "published"
    log_activity(db, admin, "publish" if service.status == "published" else "unpublish", "service",
                 f"Set service '{service.title}' to {service.status}", service.id, request)
    db.commit()
    return RedirectResponse("/admin/services", status_code=303)


@router.post("/{service_id}/delete")
def service_delete(
    service_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    service = get_or_404(db, Service, service_id)
    for package in db.scalars(select(Package).where(Package.service_id == service.id)).all():
        package.service_id = None
    log_activity(db, admin, "delete", "service", f"Deleted service '{service.title}'", service.id, request)
    db.delete(service)
    db.commit()
    flash(request, "Service deleted.")
    return RedirectResponse("/admin/services", status_code=303)


@router.post("/reorder")
def service_reorder(
    payload: OrderIn, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    apply_order(db, Service, payload.ids)
    log_activity(db, admin, "reorder", "service", "Reordered services", request=request)
    db.commit()
    return JSONResponse({"ok": True})
