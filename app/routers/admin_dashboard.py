"""Administration dashboard with business statistics."""
from datetime import timedelta

from fastapi import APIRouter, Depends, Request
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..database import get_db
from ..deps import csrf_protect, require_admin
from ..models import (
    ActivityLog, Inquiry, Media, Package, Project, ProjectImage, Service, Testimonial, utcnow,
)
from ..settings_defs import get_site_settings
from ..templating import render
from ..utils import to_int

router = APIRouter(prefix="/admin", dependencies=[Depends(require_admin), Depends(csrf_protect)])


def _count(db: Session, model, *where) -> int:
    stmt = select(func.count()).select_from(model)
    for clause in where:
        stmt = stmt.where(clause)
    return db.scalar(stmt) or 0


def _weekly_chart(db: Session, weeks: int = 8):
    """Inquiries per week for the last `weeks` weeks, as SVG-ready bars."""
    now = utcnow()
    start = now - timedelta(days=7 * weeks)
    times = db.scalars(select(Inquiry.created_at).where(Inquiry.created_at >= start)).all()
    counts = [0] * weeks
    for t in times:
        index = weeks - 1 - int((now - t).days // 7)
        if 0 <= index < weeks:
            counts[index] += 1
    peak = max(counts) or 1
    bars = []
    for i, value in enumerate(counts):
        height = int(value / peak * 80)
        bars.append({"x": 12 + i * 44, "y": 100 - height, "h": height, "value": value,
                     "label": "now" if i == weeks - 1 else f"-{weeks - 1 - i}w"})
    return bars


@router.get("")
def dashboard(request: Request, db: Session = Depends(get_db)):
    site = get_site_settings(db)
    goal = to_int(site.get("revenue_goal_ugx"), 100000) or 100000
    revenue = db.scalar(
        select(func.coalesce(func.sum(Inquiry.value_ugx), 0)).where(Inquiry.status == "won")
    ) or 0
    won = _count(db, Inquiry, Inquiry.status == "won")
    month_ago = utcnow() - timedelta(days=30)

    stats = {
        "projects_published": _count(db, Project, Project.status == "published"),
        "projects_draft": _count(db, Project, Project.status == "draft"),
        "images": _count(db, ProjectImage),
        "services": _count(db, Service, Service.status == "published"),
        "packages": _count(db, Package, Package.status == "published"),
        "testimonials": _count(db, Testimonial, Testimonial.status == "published"),
        "inquiries_total": _count(db, Inquiry),
        "inquiries_new": _count(db, Inquiry, Inquiry.is_read.is_(False)),
        "inquiries_30d": _count(db, Inquiry, Inquiry.created_at >= month_ago),
        "won": won,
        "media_files": _count(db, Media),
        "media_bytes": db.scalar(select(func.coalesce(func.sum(Media.size_bytes), 0))) or 0,
    }
    recent_inquiries = db.scalars(select(Inquiry).order_by(Inquiry.created_at.desc()).limit(5)).all()
    recent_activity = db.scalars(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(8)).all()
    return render(
        request, "admin/dashboard.html", db, site=site, stats=stats, goal=goal,
        revenue=int(revenue), progress=min(int(revenue), goal), recent_inquiries=recent_inquiries,
        recent_activity=recent_activity, chart=_weekly_chart(db),
    )
