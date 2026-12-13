"""Nested portfolio categories."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..activity import log_activity
from ..categories import build_tree, descendant_ids, flatten
from ..crud_helpers import OrderIn, apply_order, get_or_404, next_sort_order, unique_slug
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..models import AdminUser, Category, Project
from ..templating import render
from ..utils import clean, to_bool, to_int

router = APIRouter(
    prefix="/admin/categories", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)


def _back() -> RedirectResponse:
    return RedirectResponse("/admin/categories", status_code=303)


def _valid_parent(db: Session, category_id, parent_raw):
    """Parent id that exists and would not create a loop (None = top level)."""
    parent_id = to_int(parent_raw)
    if not parent_id:
        return None
    everything = db.scalars(select(Category)).all()
    if parent_id not in {c.id for c in everything}:
        return None
    if category_id is not None and parent_id in descendant_ids(everything, category_id):
        return "invalid"
    return parent_id


@router.get("")
def categories_page(request: Request, db: Session = Depends(get_db)):
    cats = db.scalars(select(Category)).all()
    tree = build_tree(cats)
    counts = dict(
        db.execute(
            select(Project.category_id, func.count()).where(Project.category_id.is_not(None)).group_by(Project.category_id)
        ).all()
    )
    return render(request, "admin/categories.html", db, tree=tree, flat=flatten(tree), counts=counts)


@router.post("/new")
async def category_new(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    form = await request.form()
    name = clean(form.get("name"), 100)
    if not name:
        flash(request, "A category name is required.", "error")
        return _back()
    parent_id = _valid_parent(db, None, form.get("parent_id"))
    cat = Category(
        name=name,
        slug=unique_slug(db, Category, name),
        description=clean(form.get("description"), 300),
        parent_id=parent_id,
        is_published=to_bool(form.get("is_published")),
        sort_order=next_sort_order(db, Category, Category.parent_id == parent_id if parent_id else Category.parent_id.is_(None)),
    )
    db.add(cat)
    db.flush()
    log_activity(db, admin, "create", "category", f"Created category '{name}'", cat.id, request)
    db.commit()
    flash(request, f"Category '{name}' created.")
    return _back()


@router.post("/{category_id}/update")
async def category_update(
    category_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    cat = get_or_404(db, Category, category_id)
    form = await request.form()
    name = clean(form.get("name"), 100)
    if not name:
        flash(request, "A category name is required.", "error")
        return _back()
    parent_id = _valid_parent(db, cat.id, form.get("parent_id"))
    if parent_id == "invalid" or parent_id == cat.id:
        flash(request, "A category cannot be placed inside itself or one of its sub-categories.", "error")
        return _back()
    cat.name = name
    cat.description = clean(form.get("description"), 300)
    cat.is_published = to_bool(form.get("is_published"))
    if parent_id != cat.parent_id:
        cat.parent_id = parent_id
        cat.sort_order = 9999
    log_activity(db, admin, "update", "category", f"Updated category '{name}'", cat.id, request)
    db.commit()
    flash(request, "Category saved.")
    return _back()


@router.post("/{category_id}/delete")
def category_delete(
    category_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    cat = get_or_404(db, Category, category_id)
    if db.scalar(select(func.count()).select_from(Category).where(Category.parent_id == cat.id)):
        flash(request, "Move or delete the sub-categories first.", "error")
        return _back()
    if db.scalar(select(func.count()).select_from(Project).where(Project.category_id == cat.id)):
        flash(request, "This category still contains projects. Move them first.", "error")
        return _back()
    log_activity(db, admin, "delete", "category", f"Deleted category '{cat.name}'", cat.id, request)
    db.delete(cat)
    db.commit()
    flash(request, "Category deleted.")
    return _back()


@router.post("/reorder")
def category_reorder(
    payload: OrderIn, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    apply_order(db, Category, payload.ids)
    log_activity(db, admin, "reorder", "category", "Reordered categories", request=request)
    db.commit()
    return JSONResponse({"ok": True})
