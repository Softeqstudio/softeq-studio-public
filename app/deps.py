"""Request dependencies: authentication, CSRF protection and flash messages."""
import time
from urllib.parse import quote

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from . import config
from .database import get_db
from .models import AdminUser
from .security import new_csrf_token, tokens_match

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


# --- flash messages ---------------------------------------------------------
def flash(request: Request, message: str, category: str = "success") -> None:
    # Re-assign the list so Starlette's Session marks itself modified.
    # In-place mutation of a nested list is invisible to the middleware,
    # which only tracks changes via __setitem__ / __delitem__.
    flashes = list(request.session.get("_flash", []))
    flashes.append([category, message])
    request.session["_flash"] = flashes


def pop_flashes(request: Request):
    return request.session.pop("_flash", [])


# --- CSRF -------------------------------------------------------------------
def get_csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = new_csrf_token()
        request.session["csrf"] = token
    return token


async def csrf_protect(request: Request) -> None:
    """Reject state-changing requests that lack the session's CSRF token.

    The token may arrive as the `X-CSRF-Token` header (JavaScript requests) or
    the hidden `csrf_token` form field (HTML forms)."""
    if request.method in SAFE_METHODS:
        return
    supplied = request.headers.get("x-csrf-token")
    if not supplied:
        content_type = request.headers.get("content-type", "").lower()
        if content_type.startswith(("application/x-www-form-urlencoded", "multipart/form-data")):
            form = await request.form()
            supplied = form.get("csrf_token")
    expected = request.session.get("csrf", "")
    if not tokens_match(expected, str(supplied or "")):
        raise HTTPException(
            status_code=403,
            detail="Your session expired or the form was invalid. Go back, refresh the page and try again.",
        )


# --- authentication ---------------------------------------------------------
def _wants_json(request: Request) -> bool:
    return (
        request.headers.get("x-requested-with") == "fetch"
        or "application/json" in request.headers.get("accept", "")
    )


def require_admin(request: Request, db: Session = Depends(get_db)) -> AdminUser:
    admin_id = request.session.get("admin_id")
    admin = db.get(AdminUser, admin_id) if admin_id else None
    fresh = (time.time() - float(request.session.get("login_at", 0))) < config.SESSION_ABSOLUTE_MAX
    if not (admin and admin.is_active and fresh):
        request.session.pop("admin_id", None)
        request.session.pop("login_at", None)
        if _wants_json(request):
            raise HTTPException(status_code=401, detail="Authentication required")
        target = request.url.path if request.method == "GET" else "/admin"
        raise HTTPException(
            status_code=303, headers={"Location": "/admin/login?next=" + quote(target)}
        )
    request.state.admin = admin
    return admin
