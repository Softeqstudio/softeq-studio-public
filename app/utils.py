"""Small, dependency-light helpers shared by routes and templates."""
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone
from typing import List, Optional

from markupsafe import Markup, escape

from . import config

EAT = timezone(timedelta(hours=3))  # East Africa Time (no daylight saving)


def slugify(text: str, max_len: int = 80) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode("ascii")
    text = re.sub(r"[^a-zA-Z0-9]+", "-", text).strip("-").lower()
    return text[:max_len].strip("-") or "item"


def to_int(value, default: Optional[int] = None) -> Optional[int]:
    try:
        return int(str(value).strip().replace(",", ""))
    except (TypeError, ValueError):
        return default


def to_bool(value) -> bool:
    return str(value).strip().lower() in {"1", "true", "on", "yes"}


def clean(value, max_len: int = 255, multiline: bool = False) -> str:
    text = "" if value is None else str(value).replace("\r\n", "\n").replace("\r", "\n")
    text = text.strip()
    if not multiline:
        text = re.sub(r"\s+", " ", text)
    return text[:max_len]


def is_http_url(value: str) -> bool:
    return bool(re.match(r"^https?://[^\s/$.?#].[^\s]*$", value or "", re.I))


def is_email(value: str) -> bool:
    return bool(re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", value or "")) and len(value) <= 200


def digits_only(value: str) -> str:
    return re.sub(r"\D", "", value or "")


def parse_date(value: str) -> Optional[date]:
    try:
        return date.fromisoformat((value or "").strip())
    except ValueError:
        return None


def split_lines(text: str) -> List[str]:
    return [ln.strip() for ln in (text or "").splitlines() if ln.strip()]


def fmt_ugx(value) -> str:
    if value is None or value == "":
        return ""
    try:
        return f"UGX {int(value):,}"
    except (TypeError, ValueError):
        return str(value)


def to_eat(value: Optional[datetime], fmt: str = "%d %b %Y, %H:%M") -> str:
    """Render a naive-UTC datetime in East Africa Time."""
    if value is None:
        return ""
    if isinstance(value, datetime):
        return value.replace(tzinfo=timezone.utc).astimezone(EAT).strftime(fmt)
    return value.strftime(fmt)


def paragraphs(text: str) -> Markup:
    """Escape text and turn blank-line separated blocks into <p> elements."""
    if not text:
        return Markup("")
    blocks = [b.strip() for b in re.split(r"\n\s*\n", str(text).replace("\r\n", "\n")) if b.strip()]
    html = "".join(
        "<p>%s</p>" % escape(block).replace("\n", Markup("<br>")) for block in blocks
    )
    return Markup(html)


def client_ip(request) -> str:
    if config.TRUST_PROXY_HEADERS:
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return (request.client.host if request.client else "unknown")[:64]
