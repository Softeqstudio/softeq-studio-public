"""First-party analytics dashboard."""
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from sqlalchemy.orm import Session

from ..analytics import analytics_ids, chart_bars, report
from ..database import get_db
from ..deps import csrf_protect, require_admin
from ..settings_defs import get_site_settings
from ..templating import render

router = APIRouter(
    prefix="/admin/analytics", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)


def _date(value: str):
    try:
        return datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None


@router.get("")
def analytics_page(
    request: Request, range: str = "30", start: str = "", end: str = "",
    db: Session = Depends(get_db),
):
    days = {"7": 7, "30": 30, "90": 90}.get(range, 30)
    start_at = _date(start)
    end_at = _date(end)
    custom = bool(start_at and end_at and end_at >= start_at)
    data = report(db, days=days, start=start_at if custom else None,
                  end=end_at.replace(hour=23, minute=59, second=59) if custom else None)
    return render(
        request, "admin/analytics.html", db,
        data=data, bars=chart_bars(data["daily"]),
        range=range if not custom else "custom",
        start=start, end=end, custom=custom,
        external=analytics_ids(get_site_settings(db)),
    )
