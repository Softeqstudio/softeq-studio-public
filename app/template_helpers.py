"""Jinja filters and globals, kept free of web-framework imports."""
from datetime import datetime
from urllib.parse import quote

from . import config
from .analytics import analytics_ids
from .branding import branding_version
from .utils import digits_only, fmt_ugx, paragraphs, split_lines, to_eat
from .storage import public_url as media_url


def asset(path: str) -> str:
    """URL for a static file with a cache-busting version."""
    try:
        version = int((config.APP_DIR / "static" / path).stat().st_mtime)
    except OSError:
        version = 0
    return f"/static/{path}?v={version}"


def wa_link(site, text=None) -> str:
    """wa.me link for the configured WhatsApp number ('' when not configured)."""
    number = digits_only(site.get("whatsapp_number", ""))
    if not number:
        return ""
    message = text if text is not None else site.get("whatsapp_message", "")
    return f"https://wa.me/{number}" + (f"?text={quote(message)}" if message else "")


def phone_link(value: str) -> str:
    return "tel:+" + digits_only(value) if digits_only(value) else ""


def branding_css_url(site) -> str:
    """Versioned URL for the dynamic brand stylesheet."""
    return f"/branding.css?v={branding_version(site)}"


def register_helpers(env) -> None:
    env.filters.update(
        ugx=fmt_ugx,
        eat=to_eat,
        paragraphs=paragraphs,
        lines=split_lines,
        digits=digits_only,
    )
    env.globals.update(
        media_url=media_url,
        asset=asset,
        branding_css_url=branding_css_url,
        analytics_ids=analytics_ids,
        wa_link=wa_link,
        phone_link=phone_link,
        site_url=config.SITE_URL,
        current_year=lambda: datetime.now().year,
        is_production=config.IS_PRODUCTION,
    )
