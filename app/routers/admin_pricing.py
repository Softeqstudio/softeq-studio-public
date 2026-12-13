"""Pricing and service package management."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..activity import log_activity
from ..crud_helpers import OrderIn, apply_order, get_or_404, next_sort_order, unique_slug
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..models import PUBLISH_STATUSES, AdminUser, Package, Service
from ..templating import render
from ..utils import clean, to_bool, to_int

router = APIRouter(
    prefix="/admin/pricing", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)
VALID_STATUS = {k for k, _ in PUBLISH_STATUSES}


def _parse(db: Session, form):
    status = form.get("status")
    price_raw = clean(form.get("price_ugx"), 15)
    price = to_int(price_raw) if price_raw else None
    service_id = to_int(form.get("service_id"))
    errors = []
    if price_raw and (price is None or price < 0):
        errors.append("The price must be a whole number of UGX (or leave it blank for a custom quote).")
    data = {
        "name": clean(form.get("name"), 100),
        "slug": clean(form.get("slug"), 90),
        "description": clean(form.get("description"), 300),
        "price_ugx": price,
        "price_prefix": clean(form.get("price_prefix"), 20),
        "price_note": clean(form.get("price_note"), 60),
        "features": clean(form.get("features"), 3000, multiline=True),
        "cta_label": clean(form.get("cta_label"), 40) or "Get started",
        "is_popular": to_bool(form.get("is_popular")),
        "service_id": service_id if service_id and db.get(Service, service_id) else None,
        "status": status if status in VALID_STATUS else "draft",
    }
    if not data["name"]:
        errors.append("A package name is required.")
    return data, errors


def _form_page(request, db, package, form, errors, status_code=200):
    services = db.scalars(select(Service).order_by(Service.sort_order, Service.id)).all()
    return render(
        request, "admin/package_form.html", db, status_code=status_code, package=package,
        form=form, errors=errors, services=services, statuses=PUBLISH_STATUSES,
    )


@router.get("")
def packages_list(request: Request, db: Session = Depends(get_db)):
    packages = db.scalars(select(Package).order_by(Package.sort_order, Package.id)).all()
    return render(request, "admin/packages.html", db, packages=packages)


@router.get("/new")
def package_new(request: Request, db: Session = Depends(get_db)):
    return _form_page(request, db, None, {"status": "draft", "price_prefix": "From", "cta_label": "Get started"}, [])


@router.post("/new")
async def package_create(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    data, errors = _parse(db, await request.form())
    if errors:
        return _form_page(request, db, None, data, errors, 400)
    package = Package(
        **{k: v for k, v in data.items() if k != "slug"},
        slug=unique_slug(db, Package, data["slug"] or data["name"]),
        sort_order=next_sort_order(db, Package),
    )
    db.add(package)
    db.flush()
    log_activity(db, admin, "create", "package", f"Created package '{package.name}'", package.id, request)
    db.commit()
    flash(request, "Package created.")
    return RedirectResponse("/admin/pricing", status_code=303)


@router.get("/{package_id}/edit")
def package_edit(package_id: int, request: Request, db: Session = Depends(get_db)):
    return _form_page(request, db, get_or_404(db, Package, package_id), {}, [])


@router.post("/{package_id}/edit")
async def package_update(
    package_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    package = get_or_404(db, Package, package_id)
    data, errors = _parse(db, await request.form())
    if errors:
        return _form_page(request, db, package, data, errors, 400)
    for key, value in data.items():
        if key != "slug":
            setattr(package, key, value)
    package.slug = unique_slug(db, Package, data["slug"] or data["name"], package.id)
    log_activity(db, admin, "update", "package", f"Updated package '{package.name}'", package.id, request)
    db.commit()
    flash(request, "Package saved.")
    return RedirectResponse("/admin/pricing", status_code=303)


@router.post("/{package_id}/status")
def package_toggle(
    package_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    package = get_or_404(db, Package, package_id)
    package.status = "draft" if package.status == "published" else "published"
    log_activity(db, admin, "publish" if package.status == "published" else "unpublish", "package",
                 f"Set package '{package.name}' to {package.status}", package.id, request)
    db.commit()
    return RedirectResponse("/admin/pricing", status_code=303)


@router.post("/{package_id}/delete")
def package_delete(
    package_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    package = get_or_404(db, Package, package_id)
    log_activity(db, admin, "delete", "package", f"Deleted package '{package.name}'", package.id, request)
    db.delete(package)
    db.commit()
    flash(request, "Package deleted.")
    return RedirectResponse("/admin/pricing", status_code=303)


@router.post("/reorder")
def package_reorder(
    payload: OrderIn, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    apply_order(db, Package, payload.ids)
    log_activity(db, admin, "reorder", "package", "Reordered pricing packages", request=request)
    db.commit()
    return JSONResponse({"ok": True})
