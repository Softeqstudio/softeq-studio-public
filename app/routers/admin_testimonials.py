"""Customer testimonials shown on the public site."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..activity import log_activity
from ..crud_helpers import OrderIn, apply_order, get_or_404, next_sort_order
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..models import PUBLISH_STATUSES, AdminUser, Testimonial
from ..templating import render
from ..utils import clean, to_int

router = APIRouter(
    prefix="/admin/testimonials", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)
VALID_STATUS = {k for k, _ in PUBLISH_STATUSES}


def _parse(form):
    status = form.get("status")
    rating = to_int(form.get("rating"), 5)
    data = {
        "author_name": clean(form.get("author_name"), 120),
        "author_role": clean(form.get("author_role"), 120),
        "company": clean(form.get("company"), 120),
        "quote": clean(form.get("quote"), 1200, multiline=True),
        "rating": min(5, max(1, rating or 5)),
        "status": status if status in VALID_STATUS else "draft",
    }
    errors = []
    if not data["author_name"]:
        errors.append("The customer's name is required.")
    if not data["quote"]:
        errors.append("The testimonial text is required.")
    return data, errors


def _form_page(request, db, item, form, errors, status_code=200):
    return render(
        request, "admin/testimonial_form.html", db, status_code=status_code, item=item,
        form=form, errors=errors, statuses=PUBLISH_STATUSES,
    )


@router.get("")
def testimonials_list(request: Request, db: Session = Depends(get_db)):
    items = db.scalars(select(Testimonial).order_by(Testimonial.sort_order, Testimonial.id)).all()
    return render(request, "admin/testimonials.html", db, items=items)


@router.get("/new")
def testimonial_new(request: Request, db: Session = Depends(get_db)):
    return _form_page(request, db, None, {"status": "draft", "rating": 5}, [])


@router.post("/new")
async def testimonial_create(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    data, errors = _parse(await request.form())
    if errors:
        return _form_page(request, db, None, data, errors, 400)
    item = Testimonial(**data, sort_order=next_sort_order(db, Testimonial))
    db.add(item)
    db.flush()
    log_activity(db, admin, "create", "testimonial", f"Added testimonial from {item.author_name}", item.id, request)
    db.commit()
    flash(request, "Testimonial added.")
    return RedirectResponse("/admin/testimonials", status_code=303)


@router.get("/{item_id}/edit")
def testimonial_edit(item_id: int, request: Request, db: Session = Depends(get_db)):
    return _form_page(request, db, get_or_404(db, Testimonial, item_id), {}, [])


@router.post("/{item_id}/edit")
async def testimonial_update(
    item_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    item = get_or_404(db, Testimonial, item_id)
    data, errors = _parse(await request.form())
    if errors:
        return _form_page(request, db, item, data, errors, 400)
    for key, value in data.items():
        setattr(item, key, value)
    log_activity(db, admin, "update", "testimonial", f"Updated testimonial from {item.author_name}", item.id, request)
    db.commit()
    flash(request, "Testimonial saved.")
    return RedirectResponse("/admin/testimonials", status_code=303)


@router.post("/{item_id}/status")
def testimonial_toggle(
    item_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    item = get_or_404(db, Testimonial, item_id)
    item.status = "draft" if item.status == "published" else "published"
    log_activity(db, admin, "publish" if item.status == "published" else "unpublish", "testimonial",
                 f"Set testimonial from {item.author_name} to {item.status}", item.id, request)
    db.commit()
    return RedirectResponse("/admin/testimonials", status_code=303)


@router.post("/{item_id}/delete")
def testimonial_delete(
    item_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    item = get_or_404(db, Testimonial, item_id)
    log_activity(db, admin, "delete", "testimonial", f"Deleted testimonial from {item.author_name}", item.id, request)
    db.delete(item)
    db.commit()
    flash(request, "Testimonial deleted.")
    return RedirectResponse("/admin/testimonials", status_code=303)


@router.post("/reorder")
def testimonial_reorder(
    payload: OrderIn, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    apply_order(db, Testimonial, payload.ids)
    log_activity(db, admin, "reorder", "testimonial", "Reordered testimonials", request=request)
    db.commit()
    return JSONResponse({"ok": True})
