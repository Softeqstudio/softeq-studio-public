"""Inquiry email notifications.

SMTP credentials come from the environment (see config). Delivery failures are
logged without secrets and never prevent an inquiry from being saved.
Messages are sent from a background task so the contact form stays fast.
"""
import logging
import re
import smtplib
from datetime import datetime, timezone
from email.message import EmailMessage
from email.utils import formataddr
from typing import Optional

from sqlalchemy.orm import Session

from . import config
from .database import SessionLocal
from .models import Inquiry, SiteSetting
from .settings_defs import get_site_settings
from .utils import is_email

logger = logging.getLogger("softeq.email")

HEADER_BREAK = re.compile(r"[\r\n]+")


def smtp_configured() -> bool:
    """True when the minimum SMTP settings are present in the environment."""
    return bool(config.SMTP_HOST and config.SMTP_FROM_EMAIL and is_email(config.SMTP_FROM_EMAIL))


def smtp_status() -> dict:
    """Safe summary for the admin interface. Never includes the password."""
    configured = smtp_configured()
    return {
        "configured": configured,
        "host": config.SMTP_HOST if configured else "",
        "port": config.SMTP_PORT if configured else "",
        "encryption": config.SMTP_ENCRYPTION if configured else "",
        "from_email": config.SMTP_FROM_EMAIL if configured else "",
        "from_name": config.SMTP_FROM_NAME if configured else "",
        "username_set": bool(config.SMTP_USERNAME),
    }


def _safe(value: str, limit: int = 200) -> str:
    """Strip header-breaking characters from a value that will go in a header."""
    return HEADER_BREAK.sub(" ", value or "").strip()[:limit]


def _record_last(db: Session, status: str, detail: str) -> None:
    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(timespec="seconds")
    for key, value in (
        ("email_last_status", status),
        ("email_last_detail", _safe(detail, 300)),
        ("email_last_at", now),
    ):
        row = db.get(SiteSetting, key)
        if row is None:
            db.add(SiteSetting(key=key, value=value))
        else:
            row.value = value


def last_delivery(db: Session) -> dict:
    def _get(key: str) -> str:
        row = db.get(SiteSetting, key)
        return row.value if row else ""

    return {
        "status": _get("email_last_status"),
        "detail": _get("email_last_detail"),
        "at": _get("email_last_at"),
    }


def _connect():
    encryption = (config.SMTP_ENCRYPTION or "starttls").lower()
    timeout = max(3, config.SMTP_TIMEOUT)
    if encryption == "ssl":
        return smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=timeout)
    client = smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=timeout)
    client.ehlo()
    if encryption == "starttls":
        client.starttls()
        client.ehlo()
    return client


def _send_message(message: EmailMessage) -> None:
    """Send one message. Raises on failure. Tests patch this function."""
    with _connect() as client:
        if config.SMTP_USERNAME:
            client.login(config.SMTP_USERNAME, config.SMTP_PASSWORD)
        client.send_message(message)


def _build(to_addr: str, subject: str, body: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((_safe(config.SMTP_FROM_NAME, 80), config.SMTP_FROM_EMAIL))
    msg["To"] = to_addr
    msg["Subject"] = _safe(subject, 200)
    msg.set_content(body)
    return msg


def _admin_body(inquiry: Inquiry, site: dict) -> str:
    link = f"{config.SITE_URL}/admin/inquiries/{inquiry.id}"
    return (
        f"New inquiry from {inquiry.name}\n"
        f"{'=' * 40}\n\n"
        f"Name:     {inquiry.name}\n"
        f"Email:    {inquiry.email or '—'}\n"
        f"Phone:    {inquiry.phone or '—'}\n"
        f"Interest: {inquiry.service_interest or '—'}\n"
        f"Budget:   {inquiry.budget or '—'}\n\n"
        f"Message:\n{inquiry.message}\n\n"
        f"Open in the admin portal:\n{link}\n"
    )


def _customer_body(inquiry: Inquiry, site: dict) -> str:
    name = site.get("site_name") or "SofTeq Studio"
    lines = [
        f"Hello {inquiry.name},",
        "",
        f"Thank you for contacting {name}. We have received your inquiry and will reply soon.",
        "",
        "For your records, here is what you sent:",
        "",
        inquiry.message,
        "",
    ]
    contact = []
    if site.get("contact_email"):
        contact.append(f"Email: {site['contact_email']}")
    if site.get("contact_phone"):
        contact.append(f"Phone: {site['contact_phone']}")
    if contact:
        lines.append("You can also reach us at:")
        lines.extend(contact)
        lines.append("")
    lines.append(f"— {name}")
    return "\n".join(lines)


def send_inquiry_emails(inquiry_id: int) -> None:
    """Send admin and (optional) customer emails for one saved inquiry.

    Opens its own database session so it can run after the request finishes.
    Already-sent messages are skipped, so a repeated call does not duplicate.
    """
    with SessionLocal() as db:
        inquiry = db.get(Inquiry, inquiry_id)
        if inquiry is None:
            return
        site = get_site_settings(db)
        notify = site.get("email_notify_admin") == "1"
        confirm = site.get("email_confirm_customer") == "1"
        recipient = (site.get("email_notify_to") or "").strip()

        if not smtp_configured():
            inquiry.email_admin_status = "skipped"
            inquiry.email_customer_status = "skipped"
            inquiry.email_error = "SMTP is not configured."
            _record_last(db, "skipped", "SMTP is not configured.")
            db.commit()
            return

        errors = []

        if notify and inquiry.email_admin_status != "sent":
            if not is_email(recipient):
                inquiry.email_admin_status = "failed"
                errors.append("Notification recipient is not a valid email address.")
            else:
                try:
                    _send_message(_build(
                        recipient,
                        f"New inquiry from {inquiry.name}",
                        _admin_body(inquiry, site),
                    ))
                    inquiry.email_admin_status = "sent"
                except Exception as exc:  # noqa: BLE001 — delivery must not raise
                    inquiry.email_admin_status = "failed"
                    errors.append(f"Admin notification failed: {type(exc).__name__}")
                    logger.warning("Admin notification failed for inquiry %s: %s", inquiry_id, type(exc).__name__)
        elif not notify:
            inquiry.email_admin_status = inquiry.email_admin_status or "disabled"

        if confirm and inquiry.email and inquiry.email_customer_status != "sent":
            if not is_email(inquiry.email):
                inquiry.email_customer_status = "failed"
                errors.append("Customer email address is not valid.")
            else:
                try:
                    name = site.get("site_name") or "SofTeq Studio"
                    _send_message(_build(
                        inquiry.email,
                        f"We received your inquiry — {name}",
                        _customer_body(inquiry, site),
                    ))
                    inquiry.email_customer_status = "sent"
                except Exception as exc:  # noqa: BLE001
                    inquiry.email_customer_status = "failed"
                    errors.append(f"Confirmation failed: {type(exc).__name__}")
                    logger.warning("Customer confirmation failed for inquiry %s: %s", inquiry_id, type(exc).__name__)
        elif not confirm:
            inquiry.email_customer_status = inquiry.email_customer_status or "disabled"

        inquiry.email_error = "; ".join(errors)[:300]
        if errors:
            _record_last(db, "failed", inquiry.email_error)
        elif inquiry.email_admin_status == "sent" or inquiry.email_customer_status == "sent":
            _record_last(db, "sent", "Inquiry email delivered.")
        else:
            _record_last(db, "skipped", "Notifications are turned off.")
        db.commit()


def send_test_email(to_addr: str) -> tuple[bool, str]:
    """Send a short test message. Returns (ok, safe message)."""
    if not smtp_configured():
        return False, "SMTP is not configured. Set the SOFTEQ_SMTP_* environment variables and restart."
    if not is_email(to_addr):
        return False, "Enter a valid recipient email address."
    try:
        _send_message(_build(
            to_addr,
            "SofTeq Studio test email",
            "This is a test message from SofTeq Studio. Email delivery is working.",
        ))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Test email failed: %s", type(exc).__name__)
        return False, f"Delivery failed ({type(exc).__name__}). Check the SMTP host, port, encryption and credentials."
    return True, f"Test email sent to {to_addr}."
