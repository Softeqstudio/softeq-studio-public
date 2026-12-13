"""Customer inquiry management."""
import csv
import io

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse, Response
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..activity import log_activity
from ..crud_helpers import get_or_404
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..models import INQUIRY_STATUSES, AdminUser, Inquiry
from ..security import csv_safe
from ..templating import render
from ..utils import clean, to_eat, to_int

router = APIRouter(
    prefix="/admin/inquiries", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)
VALID_STATUS = {k for k, _ in INQUIRY_STATUSES}
PAGE_SIZE = 20


def _filtered(q: str, status: str):
    stmt = select(Inquiry)
    if status in VALID_STATUS:
        stmt = stmt.where(Inquiry.status == status)
    if q.strip():
        like = f"%{q.strip()[:80]}%"
        stmt = stmt.where(
            or_(Inquiry.name.ilike(like), Inquiry.email.ilike(like), Inquiry.phone.ilike(like),
                Inquiry.message.ilike(like), Inquiry.service_interest.ilike(like))
        )
    return stmt


@router.get("")
def inquiries_list(
    request: Request, q: str = "", status: str = "", page: int = 1, db: Session = Depends(get_db)
):
    stmt = _filtered(q, status)
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, page), pages)
    items = db.scalars(
        stmt.order_by(Inquiry.created_at.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    ).all()
    return render(
        request, "admin/inquiries.html", db, items=items, q=q, status=status, page=page,
        pages=pages, total=total, statuses=INQUIRY_STATUSES,
    )


@router.get("/export.csv")
def inquiries_export(
    q: str = "", status: str = "", db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin), request: Request = None,
):
    rows = db.scalars(_filtered(q, status).order_by(Inquiry.created_at.desc())).all()
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["ID", "Received (EAT)", "Name", "Email", "Phone", "Interested in", "Budget",
                     "Status", "Value (UGX)", "Message", "Notes"])
    for r in rows:
        writer.writerow([
            r.id, to_eat(r.created_at), csv_safe(r.name), csv_safe(r.email), csv_safe(r.phone),
            csv_safe(r.service_interest), csv_safe(r.budget), r.status, r.value_ugx or "",
            csv_safe(r.message), csv_safe(r.notes),
        ])
    log_activity(db, admin, "export", "inquiry", f"Exported {len(rows)} inquiries to CSV", request=request)
    db.commit()
    return Response(
        buffer.getvalue(),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="softeq-inquiries.csv"'},
    )


@router.get("/{inquiry_id}")
def inquiry_detail(inquiry_id: int, request: Request, db: Session = Depends(get_db)):
    item = get_or_404(db, Inquiry, inquiry_id)
    if not item.is_read:
        item.is_read = True
        db.commit()
    return render(request, "admin/inquiry_detail.html", db, item=item, statuses=INQUIRY_STATUSES)


@router.post("/{inquiry_id}")
async def inquiry_update(
    inquiry_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    item = get_or_404(db, Inquiry, inquiry_id)
    form = await request.form()
    status = form.get("status")
    if status in VALID_STATUS:
        item.status = status
    value_raw = clean(form.get("value_ugx"), 15)
    if value_raw:
        value = to_int(value_raw)
        if value is None or value < 0:
            flash(request, "The value must be a whole number of UGX.", "error")
            return RedirectResponse(f"/admin/inquiries/{item.id}", status_code=303)
        item.value_ugx = value
    else:
        item.value_ugx = None
    item.notes = clean(form.get("notes"), 4000, multiline=True)
    item.is_read = True
    log_activity(db, admin, "update", "inquiry", f"Updated inquiry from {item.name} ({item.status})", item.id, request)
    db.commit()
    flash(request, "Inquiry updated.")
    return RedirectResponse(f"/admin/inquiries/{item.id}", status_code=303)


@router.post("/{inquiry_id}/delete")
def inquiry_delete(
    inquiry_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    item = get_or_404(db, Inquiry, inquiry_id)
    log_activity(db, admin, "delete", "inquiry", f"Deleted inquiry from {item.name}", item.id, request)
    db.delete(item)
    db.commit()
    flash(request, "Inquiry deleted.")
    return RedirectResponse("/admin/inquiries", status_code=303)
