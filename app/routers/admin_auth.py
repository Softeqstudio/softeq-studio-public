"""Administrator sign-in, sign-out and account (password) management."""
import time
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from .. import config
from ..activity import log_activity
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..models import AdminUser, LoginAttempt, utcnow
from ..security import (
    dummy_hash,
    hash_password,
    lockout_remaining,
    new_csrf_token,
    password_problems,
    safe_next,
    verify_password,
)
from ..templating import render
from ..utils import client_ip

router = APIRouter(prefix="/admin", dependencies=[Depends(csrf_protect)])


def _epoch(dt: datetime) -> float:
    return dt.replace(tzinfo=timezone.utc).timestamp()


def _wait_seconds(db: Session, ip: str, username: str) -> int:
    """Seconds the client must wait because of too many recent failures."""
    cutoff = utcnow() - timedelta(seconds=config.LOGIN_WINDOW_SECONDS)
    now = time.time()
    waits = [0]
    by_ip = db.scalars(
        select(LoginAttempt.created_at).where(
            LoginAttempt.succeeded.is_(False),
            LoginAttempt.created_at >= cutoff,
            LoginAttempt.ip == ip,
        )
    ).all()
    waits.append(
        lockout_remaining(
            [_epoch(t) for t in by_ip], now, config.LOGIN_MAX_FAILURES, config.LOGIN_WINDOW_SECONDS
        )
    )
    if username:
        by_user = db.scalars(
            select(LoginAttempt.created_at).where(
                LoginAttempt.succeeded.is_(False),
                LoginAttempt.created_at >= cutoff,
                LoginAttempt.username == username.lower(),
            )
        ).all()
        # Per-account limit is looser so one attacker cannot lock the owner out easily.
        waits.append(
            lockout_remaining(
                [_epoch(t) for t in by_user],
                now,
                config.LOGIN_MAX_FAILURES * 2,
                config.LOGIN_WINDOW_SECONDS,
            )
        )
    return max(waits)


@router.get("/login")
def login_form(request: Request, next: str = "/admin", db: Session = Depends(get_db)):
    if request.session.get("admin_id"):
        return RedirectResponse("/admin", status_code=303)
    return render(request, "admin/login.html", db, next=safe_next(next))


@router.post("/login")
def login_submit(
    request: Request,
    username: str = Form(""),
    password: str = Form(""),
    next: str = Form("/admin"),
    db: Session = Depends(get_db),
):
    ip = client_ip(request)
    username = username.strip()[:64]

    wait = _wait_seconds(db, ip, username)
    if wait:
        minutes = max(1, (wait + 59) // 60)
        return render(
            request, "admin/login.html", db, status_code=429, next=safe_next(next),
            error=f"Too many failed attempts. Try again in about {minutes} minute(s).",
        )

    admin = db.scalar(select(AdminUser).where(func.lower(AdminUser.username) == username.lower()))
    # Always run one hash verification so timing does not reveal valid usernames.
    valid = verify_password(password, admin.password_hash if admin else dummy_hash())
    ok = bool(admin and admin.is_active and valid)

    db.add(LoginAttempt(ip=ip, username=username.lower(), succeeded=ok))
    db.execute(delete(LoginAttempt).where(LoginAttempt.created_at < utcnow() - timedelta(days=7)))

    if not ok:
        db.commit()
        return render(
            request, "admin/login.html", db, status_code=401, next=safe_next(next),
            error="Invalid username or password.", username=username,
        )

    request.session.clear()  # new session on login (prevents session fixation)
    request.session["admin_id"] = admin.id
    request.session["login_at"] = time.time()
    request.session["csrf"] = new_csrf_token()
    admin.last_login_at = utcnow()
    log_activity(db, admin, "login", "session", f"{admin.username} signed in", request=request)
    db.commit()
    if admin.must_change_password:
        flash(request, "Please change the generated password now.", "warning")
        return RedirectResponse("/admin/account", status_code=303)
    return RedirectResponse(safe_next(next), status_code=303)


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/admin/login", status_code=303)


# --- account ----------------------------------------------------------------
account_router = APIRouter(
    prefix="/admin/account", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)


@account_router.get("")
def account_page(request: Request, db: Session = Depends(get_db)):
    return render(request, "admin/account.html", db)


@account_router.post("")
def account_change_password(
    request: Request,
    current_password: str = Form(""),
    new_password: str = Form(""),
    confirm_password: str = Form(""),
    display_name: str = Form(""),
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    errors = []
    if not verify_password(current_password, admin.password_hash):
        errors.append("Your current password is not correct.")
    if new_password != confirm_password:
        errors.append("The new passwords do not match.")
    errors += password_problems(new_password)
    if new_password and new_password == current_password:
        errors.append("The new password must be different from the current one.")
    if errors:
        return render(request, "admin/account.html", db, status_code=400, errors=errors)
    admin.password_hash = hash_password(new_password)
    admin.must_change_password = False
    if display_name.strip():
        admin.display_name = display_name.strip()[:120]
    log_activity(db, admin, "update", "account", "Changed administrator password", admin.id, request)
    db.commit()
    request.session["csrf"] = new_csrf_token()
    flash(request, "Password updated.")
    return RedirectResponse("/admin/account", status_code=303)
