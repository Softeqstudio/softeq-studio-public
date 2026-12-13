"""Template engine and the shared `render` helper."""
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.templating import Jinja2Templates

from . import config
from .deps import get_csrf_token, pop_flashes
from .models import Inquiry
from .settings_defs import DEFAULTS, get_site_settings
from .template_helpers import register_helpers

templates = Jinja2Templates(directory=str(config.APP_DIR / "templates"))
register_helpers(templates.env)


def render(
    request,
    name: str,
    db: Optional[Session] = None,
    status_code: int = 200,
    **context,
):
    context.setdefault("site", get_site_settings(db) if db is not None else dict(DEFAULTS))
    # Lazily creates the CSRF token, so pages without forms set no cookie.
    context["csrf_token"] = lambda: get_csrf_token(request)
    context["flashes"] = pop_flashes(request)
    context["current_path"] = request.url.path
    admin = getattr(request.state, "admin", None)
    context["admin"] = admin
    if admin is not None and db is not None:
        context["new_inquiries"] = (
            db.scalar(select(func.count()).select_from(Inquiry).where(Inquiry.is_read.is_(False)))
            or 0
        )
    return templates.TemplateResponse(request, name, context, status_code=status_code)
