"""Administrator activity history."""
from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import csrf_protect, require_admin
from ..models import ActivityLog
from ..templating import render

router = APIRouter(
    prefix="/admin/activity", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)
PAGE_SIZE = 40


@router.get("")
def activity_list(request: Request, entity: str = "", page: int = 1, db: Session = Depends(get_db)):
    stmt = select(ActivityLog)
    count_stmt = select(func.count()).select_from(ActivityLog)
    if entity:
        stmt = stmt.where(ActivityLog.entity_type == entity[:30])
        count_stmt = count_stmt.where(ActivityLog.entity_type == entity[:30])
    total = db.scalar(count_stmt) or 0
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, page), pages)
    items = db.scalars(
        stmt.order_by(ActivityLog.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    ).all()
    entities = db.scalars(select(ActivityLog.entity_type).distinct().order_by(ActivityLog.entity_type)).all()
    return render(
        request, "admin/activity.html", db, items=items, entity=entity, entities=entities,
        page=page, pages=pages, total=total,
    )
