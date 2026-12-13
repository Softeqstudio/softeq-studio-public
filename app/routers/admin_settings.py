"""Website settings."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from ..activity import log_activity
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..media_utils import UploadError, delete_files, process_and_store
from ..models import AdminUser
from ..settings_defs import (
    SETTING_DEFS, SETTING_GROUPS, get_site_settings, save_site_settings,
)
from ..templating import render
from ..utils import clean, digits_only, is_email, is_http_url, to_bool, to_int
from ..branding import normalize_hex
from ..analytics import normalize_ga4, normalize_pixel
from ..email_service import last_delivery, send_test_email, smtp_status

router = APIRouter(
    prefix="/admin/settings", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)

# Branding assets: (setting key, human label, max bytes)
BRANDING_ASSETS = (
    ("logo_path", "Logo", 2 * 1024 * 1024),
    ("favicon_path", "Favicon", 512 * 1024),
)


def _collect(form, current: dict):
    values = dict(current)
    errors = []
    for definition in SETTING_DEFS:
        key, kind = definition["key"], definition["type"]
        if kind == "image":
            continue
        if key not in form:
            continue
        raw = form.get(key)
        multiline = kind == "textarea"
        value = clean(raw, 4000 if multiline else 300, multiline=multiline)
        label = definition["label"]
        if kind == "url" and value and not is_http_url(value):
            errors.append(f"{label} must start with http:// or https://")
        elif kind == "email" and value and not is_email(value):
            errors.append(f"{label} is not a valid email address.")
        elif key == "whatsapp_number":
            value = digits_only(value)
            if value and not (8 <= len(value) <= 15):
                errors.append("The WhatsApp number must be 8-15 digits including the country code.")
        elif kind == "number" and value:
            number = to_int(value)
            if number is None or number < 0:
                errors.append(f"{label} must be a whole number.")
            else:
                value = str(number)
        elif kind == "color":
            safe = normalize_hex(value)
            if not safe:
                errors.append(f"{label} must be a hexadecimal colour in the form #RRGGBB.")
            else:
                value = safe
        elif kind == "bool":
            value = "1" if to_bool(raw) else "0"
        elif key == "ga4_measurement_id":
            value = value.upper()
            if value and not normalize_ga4(value):
                errors.append("Google Analytics ID must look like G-XXXXXXXX (letters and numbers only).")
        elif key == "meta_pixel_id":
            if value and not normalize_pixel(value):
                errors.append("Meta Pixel ID must be a number, 5 to 20 digits.")
        values[key] = value
    # Unchecked boxes are omitted from the form, so treat missing bools as off.
    for definition in SETTING_DEFS:
        if definition["type"] == "bool" and definition["key"] not in form:
            values[definition["key"]] = "0"
    return values, errors


async def _handle_branding(form, current: dict) -> tuple[dict, list]:
    """Process logo/favicon uploads or clears. Returns (updates, errors).

    Files are validated and stored only when accepted. Existing files are
    deleted when replaced or cleared.
    """
    updates: dict = {}
    errors: list = []
    for key, label, max_bytes in BRANDING_ASSETS:
        upload = form.get(key)
        # Duck-type: Starlette/FastAPI UploadFile both expose filename + read.
        has_file = getattr(upload, "filename", None) and hasattr(upload, "read")
        wants_clear = bool(form.get(f"clear_{key}"))

        if has_file:
            data = await upload.read(max_bytes + 1)
            if len(data) > max_bytes:
                errors.append(f"{label} is larger than {max_bytes // 1024} KB.")
                continue
            try:
                info = process_and_store(data, upload.filename)
            except UploadError as exc:
                errors.append(f"{label}: {exc}")
                continue
            # Branding only needs the main image; drop the unused thumbnail.
            delete_files(info.get("thumb_path", ""))
            old = current.get(key) or ""
            if old and old != info["path"]:
                delete_files(old)
            updates[key] = info["path"]
        elif wants_clear:
            old = current.get(key) or ""
            if old:
                delete_files(old)
            updates[key] = ""
    return updates, errors


def _settings_context(db: Session) -> dict:
    return {
        "values": get_site_settings(db),
        "defs": SETTING_DEFS,
        "groups": SETTING_GROUPS,
        "smtp": smtp_status(),
        "last_email": last_delivery(db),
    }


@router.get("")
def settings_page(request: Request, db: Session = Depends(get_db)):
    return render(
        request, "admin/settings.html", db, errors=[], **_settings_context(db),
    )


@router.post("/test-email")
async def settings_test_email(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    form = await request.form()
    site = get_site_settings(db)
    recipient = clean(form.get("test_recipient") or site.get("email_notify_to"), 200)
    ok, message = send_test_email(recipient)
    from ..email_service import _record_last
    _record_last(db, "sent" if ok else "failed", message)
    db.commit()
    flash(request, message, "success" if ok else "error")
    return RedirectResponse("/admin/settings", status_code=303)


@router.post("")
async def settings_save(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    form = await request.form()
    current = get_site_settings(db)
    values, errors = _collect(form, current)
    branding_updates, branding_errors = await _handle_branding(form, current)
    errors.extend(branding_errors)

    # Apply branding changes (or keep current paths on validation error).
    for key, _, _ in BRANDING_ASSETS:
        values[key] = branding_updates.get(key, current.get(key, ""))

    if errors:
        # Discard any files we already stored; they will not be referenced.
        for key, new_path in branding_updates.items():
            if new_path and new_path != current.get(key):
                delete_files(new_path)
        for key, _, _ in BRANDING_ASSETS:
            values[key] = current.get(key, "")
        return render(
            request, "admin/settings.html", db, status_code=400, errors=errors,
            **{**_settings_context(db), "values": values},
        )

    save_site_settings(db, values)
    log_activity(db, admin, "update", "settings", "Updated website settings", request=request)
    db.commit()
    flash(request, "Settings saved.")
    return RedirectResponse("/admin/settings", status_code=303)