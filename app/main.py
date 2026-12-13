"""SofTeq Studio application entry point.

Run:  uvicorn app.main:app --reload
"""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.middleware.httpsredirect import HTTPSRedirectMiddleware
from starlette.middleware.sessions import SessionMiddleware

from . import config
from .analytics import analytics_ids, record_page_view, should_track
from .database import SessionLocal, init_db
from .routers import (
    admin_activity, admin_analytics, admin_auth, admin_categories, admin_dashboard, admin_inquiries,
    admin_media, admin_portfolio, admin_pricing, admin_services, admin_settings,
    admin_testimonials, public,
)
from .seed import ensure_admin, seed_content
from .templating import render

logger = logging.getLogger("softeq")

CSP = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
    "connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; frame-ancestors 'none'"
)
GA_CSP = (
    "default-src 'self'; img-src 'self' data: https://www.google-analytics.com https://www.googletagmanager.com; "
    "style-src 'self'; script-src 'self' https://www.googletagmanager.com https://www.google-analytics.com; "
    "connect-src 'self' https://www.google-analytics.com https://www.googletagmanager.com; "
    "font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
PIXEL_EXTRA_SCRIPT = " https://connect.facebook.net"
PIXEL_EXTRA_IMG = " https://www.facebook.com"
PIXEL_EXTRA_CONNECT = " https://www.facebook.com https://connect.facebook.net"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    with SessionLocal() as db:
        ensure_admin(db)
        seed_content(db)
    yield


# API docs are switched off: this is an HTML application, not a public API.
app = FastAPI(title="SofTeq Studio", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

app.add_middleware(
    SessionMiddleware,
    secret_key=config.SECRET_KEY,
    session_cookie=config.SESSION_COOKIE,
    max_age=config.SESSION_MAX_AGE,
    same_site="lax",
    https_only=config.HTTPS_ONLY,
)


def _csp_for(site) -> str:
    ids = analytics_ids(site)
    policy = GA_CSP if ids["ga4"] else CSP

    if config.STORAGE_BACKEND == "supabase":
        policy = policy.replace(
            "img-src 'self' data:",
            "img-src 'self' data: " + config.SUPABASE_URL,
        )

    if ids["pixel"]:
        policy = policy.replace("script-src 'self'", "script-src 'self'" + PIXEL_EXTRA_SCRIPT)
        policy = policy.replace("img-src 'self' data:", "img-src 'self' data:" + PIXEL_EXTRA_IMG)
        policy = policy.replace("connect-src 'self'", "connect-src 'self'" + PIXEL_EXTRA_CONNECT)
    return policy


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > config.MAX_REQUEST_BYTES:
        return JSONResponse({"detail": "Request too large"}, status_code=413)

    response = await call_next(request)
    site = {}
    try:
        with SessionLocal() as db:
            from .settings_defs import get_site_settings
            site = get_site_settings(db)
            if should_track(request.method, request.url.path, response.status_code,
                            response.headers.get("content-type", "")):
                key = record_page_view(
                    db, request.url.path, request.headers.get("referer", ""),
                    request.cookies.get("softeq_vid", ""), request.url.hostname,
                )
                if request.cookies.get("softeq_vid") != key:
                    response.set_cookie(
                        "softeq_vid", key, max_age=60 * 60 * 24 * 365,
                        samesite="lax", httponly=True, secure=config.HTTPS_ONLY,
                    )
    except Exception:
        logger.exception("Analytics recording skipped")

    headers = response.headers
    headers["X-Content-Type-Options"] = "nosniff"
    headers["X-Frame-Options"] = "DENY"
    headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    headers["Content-Security-Policy"] = _csp_for(site)
    if config.IS_PRODUCTION:
        headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

    path = request.url.path
    if path.startswith("/admin"):
        headers["Cache-Control"] = "no-store"
    elif path.startswith("/media/"):
        headers["Cache-Control"] = "public, max-age=31536000, immutable"  # random file names
    elif path.startswith("/static/"):
        headers["Cache-Control"] = "public, max-age=86400"
    return response


if config.FORCE_HTTPS:
    # Added last so it is the outermost layer and redirects before anything else runs.
    app.add_middleware(HTTPSRedirectMiddleware)

app.mount("/static", StaticFiles(directory=str(config.APP_DIR / "static")), name="static")
app.mount("/media", StaticFiles(directory=str(config.UPLOAD_DIR)), name="media")

for module in (
    public, admin_auth, admin_dashboard, admin_portfolio, admin_categories, admin_services,
    admin_pricing, admin_testimonials, admin_media, admin_settings, admin_inquiries,
    admin_activity, admin_analytics,
):
    app.include_router(module.router)
app.include_router(admin_auth.account_router)


# --- error pages ------------------------------------------------------------
ERROR_TEXT = {
    400: ("Something was missing", "The request could not be processed. Please go back and check the form."),
    403: ("Not allowed", "Your session expired or the form was invalid. Go back, refresh the page and try again."),
    404: ("Page not found", "The page you are looking for does not exist or is no longer available."),
    405: ("Not allowed", "That action is not available."),
    413: ("File too large", "The upload is larger than the server allows."),
}


def _error_response(request: Request, status_code: int, message: str = ""):
    if "application/json" in request.headers.get("accept", "") or request.headers.get("x-requested-with") == "fetch":
        return JSONResponse({"detail": message or ERROR_TEXT.get(status_code, ("", ""))[1]}, status_code=status_code)
    title, text = ERROR_TEXT.get(status_code, ("Something went wrong", "An unexpected error occurred."))
    if status_code == 403 and message:
        text = message
    try:
        with SessionLocal() as db:
            return render(
                request, "public/error.html", db, status_code=status_code, code=status_code,
                title=title, text=text, seo={"title": title, "noindex": True, "path": request.url.path},
            )
    except Exception:  # e.g. a 500 raised outside the session layer: never fail while reporting failure
        logger.exception("Could not render the error page")
        return HTMLResponse(
            f"<!doctype html><title>{title}</title><h1>{title}</h1><p>{text}</p>",
            status_code=status_code,
        )


@app.exception_handler(StarletteHTTPException)
async def http_exception_handler(request: Request, exc: StarletteHTTPException):
    location = (exc.headers or {}).get("Location")
    if exc.status_code in (301, 302, 303, 307, 308) and location:
        return RedirectResponse(location, status_code=exc.status_code)
    if exc.status_code == 401:
        return JSONResponse({"detail": "Authentication required"}, status_code=401)
    return _error_response(request, exc.status_code, exc.detail if exc.status_code == 403 else "")


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return _error_response(request, 400)


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled error on %s", request.url.path)
    return _error_response(request, 500)
