"""First-party analytics and tracking-ID validation.

Page views are recorded without IP addresses, query strings or full user
agents. A random visitor key (not derived from personal data) is used only to
estimate unique visitors. Google Analytics and Meta Pixel load only after
consent and only with validated IDs.
"""
import re
import secrets
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Inquiry, PageView, utcnow

GA4_RE = re.compile(r"^G-[A-Z0-9]{6,12}$")
PIXEL_RE = re.compile(r"^\d{5,20}$")
VISITOR_RE = re.compile(r"^[a-f0-9]{16}$")
VISITOR_COOKIE = "softeq_vid"

SKIP_PREFIXES = ("/admin", "/static", "/media")
SKIP_PATHS = {"/branding.css", "/healthz", "/robots.txt", "/sitemap.xml", "/favicon.ico"}


def normalize_ga4(value: str) -> str:
    value = (value or "").strip().upper()
    return value if GA4_RE.match(value) else ""


def normalize_pixel(value: str) -> str:
    value = (value or "").strip()
    return value if PIXEL_RE.match(value) else ""


def analytics_ids(site: Dict[str, str]) -> Dict[str, str]:
    """Validated public tracking IDs. Empty string means disabled."""
    return {
        "ga4": normalize_ga4(site.get("ga4_measurement_id", "")),
        "pixel": normalize_pixel(site.get("meta_pixel_id", "")),
    }


def _safe_path(path: str) -> str:
    path = (path or "/").split("?", 1)[0].split("#", 1)[0]
    path = re.sub(r"/+", "/", path)[:200]
    return path or "/"


def _referrer_host(referrer: str, site_host: str) -> str:
    if not referrer:
        return ""
    host = (urlparse(referrer).hostname or "").lower()[:120]
    if not host or host == site_host:
        return ""
    return host


def record_page_view(db: Session, path: str, referrer: str, visitor_key: str, site_host: str) -> str:
    """Store one page view and return the visitor key to set as a cookie."""
    key = visitor_key if VISITOR_RE.match(visitor_key or "") else secrets.token_hex(8)
    db.add(PageView(
        path=_safe_path(path),
        referrer_host=_referrer_host(referrer, site_host),
        visitor_key=key,
    ))
    db.commit()
    return key


def should_track(method: str, path: str, status: int, content_type: str) -> bool:
    if method != "GET" or status != 200:
        return False
    if path.startswith(SKIP_PREFIXES) or path in SKIP_PATHS:
        return False
    return "text/html" in (content_type or "")


def _range(days: Optional[int], start: Optional[datetime], end: Optional[datetime]):
    now = utcnow()
    if start and end:
        return start, end
    days = days or 30
    return now - timedelta(days=days), now


def report(db: Session, days: int = 30, start: Optional[datetime] = None,
           end: Optional[datetime] = None) -> dict:
    """Aggregate first-party numbers for the admin dashboard."""
    start_at, end_at = _range(days, start, end)
    views = db.scalars(
        select(PageView).where(PageView.created_at >= start_at, PageView.created_at <= end_at)
    ).all()
    inquiries = db.scalars(
        select(Inquiry).where(Inquiry.created_at >= start_at, Inquiry.created_at <= end_at)
    ).all()

    visitors = len({v.visitor_key for v in views if v.visitor_key})
    page_views = len(views)
    inquiry_count = len(inquiries)
    conversion = round(inquiry_count / visitors * 100, 1) if visitors else None

    # Daily series
    span = max(1, (end_at.date() - start_at.date()).days + 1)
    daily = []
    for offset in range(span):
        day = start_at.date() + timedelta(days=offset)
        daily.append({
            "day": day.isoformat(),
            "label": day.strftime("%d %b") if span <= 14 else day.strftime("%d"),
            "views": 0,
            "inquiries": 0,
        })
    index = {row["day"]: row for row in daily}
    for view in views:
        row = index.get(view.created_at.date().isoformat())
        if row:
            row["views"] += 1
    for item in inquiries:
        row = index.get(item.created_at.date().isoformat())
        if row:
            row["inquiries"] += 1

    pages: Dict[str, int] = {}
    sources: Dict[str, int] = {}
    for view in views:
        pages[view.path] = pages.get(view.path, 0) + 1
        source = view.referrer_host or "Direct"
        sources[source] = sources.get(source, 0) + 1
    interests: Dict[str, int] = {}
    for item in inquiries:
        label = (item.service_interest or "").strip() or "Not specified"
        interests[label] = interests.get(label, 0) + 1

    def top(mapping: Dict[str, int], limit: int = 8) -> List[dict]:
        return [{"label": k, "count": v} for k, v in sorted(mapping.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]]

    return {
        "start": start_at.date().isoformat(),
        "end": end_at.date().isoformat(),
        "page_views": page_views,
        "visitors": visitors,
        "inquiries": inquiry_count,
        "conversion": conversion,
        "daily": daily,
        "pages": top(pages),
        "sources": top(sources),
        "interests": top(interests),
        "empty": page_views == 0 and inquiry_count == 0,
    }


def chart_bars(daily: List[dict], key: str = "views") -> List[dict]:
    """SVG-ready bars for a daily series. Caps the displayed points for readability."""
    points = daily
    if len(points) > 31:
        # Weekly buckets for long ranges.
        buckets = []
        for i in range(0, len(points), 7):
            chunk = points[i:i + 7]
            buckets.append({
                "label": chunk[0]["label"],
                "value": sum(p[key] for p in chunk),
            })
        points = buckets
    else:
        points = [{"label": p["label"], "value": p[key]} for p in points]
    peak = max((p["value"] for p in points), default=0) or 1
    count = max(1, len(points))
    gap = 8
    width = max(10, min(28, int((520 - gap * count) / count)))
    bars = []
    for i, point in enumerate(points):
        height = int(point["value"] / peak * 80)
        bars.append({
            "x": 8 + i * (width + gap),
            "y": 100 - height,
            "w": width,
            "h": height,
            "value": point["value"],
            "label": point["label"],
        })
    return bars
