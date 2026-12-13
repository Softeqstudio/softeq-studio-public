"""Shared helpers for admin CRUD routes."""
from typing import List, Optional, Sequence

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from .utils import slugify


class OrderIn(BaseModel):
    ids: List[int]


def unique_slug(db: Session, model, base: str, exclude_id: Optional[int] = None) -> str:
    slug = slugify(base)
    candidate, n = slug, 2
    while True:
        stmt = select(model.id).where(model.slug == candidate)
        if exclude_id is not None:
            stmt = stmt.where(model.id != exclude_id)
        if db.scalar(stmt) is None:
            return candidate
        candidate = f"{slug}-{n}"
        n += 1


def apply_order(db: Session, model, ids: Sequence[int]) -> None:
    """Set sort_order to each id's position in the submitted list."""
    ids = list(dict.fromkeys(ids))[:1000]
    if not ids:
        return
    rows = {r.id: r for r in db.scalars(select(model).where(model.id.in_(ids))).all()}
    for position, item_id in enumerate(ids):
        if item_id in rows:
            rows[item_id].sort_order = position


def get_or_404(db: Session, model, item_id: int):
    item = db.get(model, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Not found")
    return item


def next_sort_order(db: Session, model, *where) -> int:
    from sqlalchemy import func

    stmt = select(func.max(model.sort_order))
    for clause in where:
        stmt = stmt.where(clause)
    current = db.scalar(stmt)
    return (current if current is not None else -1) + 1
