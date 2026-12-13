"""End-to-end tests. They need the full stack (fastapi, sqlalchemy, httpx) and are
skipped automatically where those are not installed."""
import io
import re

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sqlalchemy")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402
from PIL import Image  # noqa: E402

from app.main import app  # noqa: E402

USER, PASSWORD = "owner", "Test-Password-123"


@pytest.fixture(scope="module")
def client():
    with TestClient(app) as c:
        yield c


def token(html: str) -> str:
    return re.search(r'name="csrf_token" value="([^"]+)"', html).group(1)


def login(c):
    page = c.get("/admin/login")
    r = c.post("/admin/login", data={"username": USER, "password": PASSWORD, "csrf_token": token(page.text)},
               follow_redirects=False)
    assert r.status_code == 303, r.text
    return r


def admin_token(c):
    return re.search(r'name="csrf-token" content="([^"]+)"', c.get("/admin").text).group(1)


def png():
    buf = io.BytesIO()
    Image.new("RGB", (800, 600), (10, 100, 200)).save(buf, "PNG")
    return buf.getvalue()


def test_public_pages_load(client):
    for path in ["/", "/services", "/portfolio", "/pricing", "/about", "/contact", "/robots.txt",
                 "/sitemap.xml", "/healthz"]:
        assert client.get(path).status_code == 200, path
    assert client.get("/portfolio/does-not-exist").status_code == 404


def test_security_headers(client):
    r = client.get("/")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "default-src 'self'" in r.headers["content-security-policy"]


def test_admin_requires_login_and_registration_is_disabled(client):
    fresh = TestClient(app)
    for path in ["/admin", "/admin/portfolio", "/admin/settings", "/admin/media", "/admin/inquiries"]:
        r = fresh.get(path, follow_redirects=False)
        assert r.status_code == 303 and "/admin/login" in r.headers["location"], path
    assert fresh.post("/admin/portfolio/new", data={"title": "x"}, follow_redirects=False).status_code == 303
    assert client.get("/register").status_code == 404
    assert client.get("/admin/register").status_code == 404


def test_login_rejects_bad_password_and_throttles():
    c = TestClient(app)
    page = c.get("/admin/login")
    t = token(page.text)
    codes = [c.post("/admin/login", data={"username": "ghost", "password": "nope", "csrf_token": t}).status_code
             for _ in range(7)]
    assert codes[0] == 401 and 429 in codes

    # The throttle test deliberately creates lockout records. Remove only its
    # test data so later tests can exercise successful logins from the same
    # TestClient IP without waiting for the real 15-minute security window.
    from app.database import SessionLocal
    from app.models import LoginAttempt
    from sqlalchemy import delete

    with SessionLocal() as db:
        db.execute(delete(LoginAttempt))
        db.commit()


def test_csrf_is_enforced(client):
    login(client)
    r = client.post("/admin/portfolio/new", data={"title": "No token"}, follow_redirects=False)
    assert r.status_code == 403


def test_full_portfolio_flow_and_publish(client):
    login(client)
    t = admin_token(client)

    cat = client.post("/admin/categories/new", data={"name": "Websites", "csrf_token": t, "is_published": "on"},
                      follow_redirects=False)
    assert cat.status_code == 303

    r = client.post("/admin/portfolio/new", data={"title": "Demo Shop", "summary": "A shop", "status": "draft",
                                                   "csrf_token": t}, follow_redirects=False)
    assert r.status_code == 303
    images_url = r.headers["location"]
    pid = re.search(r"/portfolio/(\d+)/images", images_url).group(1)

    assert client.get("/portfolio/demo-shop").status_code == 200  # admin can preview the draft
    assert TestClient(app).get("/portfolio/demo-shop").status_code == 404  # public cannot

    client.post(f"/admin/portfolio/{pid}/groups/new", data={"name": "Homepage", "csrf_token": t})
    up = client.post(f"/admin/portfolio/{pid}/images/upload", data={"csrf_token": t},
                     files=[("files", ("a.png", png(), "image/png")), ("files", ("b.png", png(), "image/png"))],
                     follow_redirects=False)
    assert up.status_code == 303
    bad = client.post(f"/admin/portfolio/{pid}/images/upload", data={"csrf_token": t},
                      files=[("files", ("evil.php", b"<?php ?>", "image/png"))], follow_redirects=True)
    assert "allowed" in bad.text or "valid image" in bad.text

    page = client.get(images_url).text
    assert page.count('class="img-card') == 2 and "Cover" in page

    pub = client.post(f"/admin/portfolio/{pid}/status", data={"status": "published", "csrf_token": t},
                      follow_redirects=False)
    assert pub.status_code == 303
    public = TestClient(app)
    assert public.get("/portfolio/demo-shop").status_code == 200
    assert "Demo Shop" in public.get("/portfolio").text


def test_inquiry_submission_and_management(client):
    c = TestClient(app)
    page = c.get("/contact")
    r = c.post("/contact", data={"name": "Jane", "email": "jane@example.com", "message": "I need a website please.",
                                 "csrf_token": token(page.text)}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/contact/thanks"
    bad = c.post("/contact", data={"name": "", "message": "x", "csrf_token": token(page.text)})
    assert bad.status_code == 400
    assert c.post("/contact", data={"name": "A", "message": "no token here at all"}).status_code == 403

    login(client)
    assert "Jane" in client.get("/admin/inquiries").text
    assert client.get("/admin/inquiries/export.csv").headers["content-type"].startswith("text/csv")


def test_settings_validation(client):
    login(client)
    t = admin_token(client)
    r = client.post("/admin/settings", data={"csrf_token": t, "social_facebook": "javascript:alert(1)"})
    assert r.status_code == 400


def test_logo_and_favicon_upload_replace_and_fallback(client):
    login(client)
    t = admin_token(client)

    # Default branding is present
    home = client.get("/").text
    assert 'class="brand-mark"' in home
    assert "/static/img/favicon.svg" in home

    # Successful logo + favicon upload
    r = client.post(
        "/admin/settings",
        data={"csrf_token": t},
        files=[
            ("logo_path", ("logo.png", png(), "image/png")),
            ("favicon_path", ("fav.png", png(), "image/png")),
        ],
        follow_redirects=True,
    )
    assert r.status_code == 200
    assert "Settings saved." in r.text
    assert "brand-preview-img" in r.text

    home = client.get("/").text
    assert 'class="brand-logo"' in home
    assert "/media/" in home
    assert 'class="brand-mark"' not in home
    assert "/static/img/favicon.svg" not in home

    # Invalid file rejected
    bad = client.post(
        "/admin/settings",
        data={"csrf_token": t},
        files=[("logo_path", ("evil.php", b"<?php ?>", "image/png"))],
        follow_redirects=True,
    )
    assert bad.status_code == 400
    assert "allowed" in bad.text or "valid image" in bad.text

    # Oversized logo rejected
    big = client.post(
        "/admin/settings",
        data={"csrf_token": t},
        files=[("logo_path", ("big.png", b"x" * (2 * 1024 * 1024 + 10), "image/png"))],
        follow_redirects=True,
    )
    assert big.status_code == 400
    assert "larger than" in big.text

    # Revert to default
    clear = client.post(
        "/admin/settings",
        data={"csrf_token": t, "clear_logo_path": "on", "clear_favicon_path": "on"},
        follow_redirects=True,
    )
    assert clear.status_code == 200
    home = client.get("/").text
    assert 'class="brand-mark"' in home
    assert "/static/img/favicon.svg" in home
    assert 'class="brand-logo"' not in home


def test_brand_colours_save_reject_reset_and_render(client):
    login(client)
    t = admin_token(client)

    # Defaults are applied via the dynamic stylesheet
    home = client.get("/")
    assert "/branding.css" in home.text
    css = client.get("/branding.css")
    assert css.status_code == 200
    assert "--brand:#2563eb" in css.text
    assert "--bg:#ffffff" in css.text

    # Save a valid palette
    r = client.post(
        "/admin/settings",
        data={
            "csrf_token": t,
            "color_primary": "#112233",
            "color_secondary": "#0a1520",
            "color_accent": "#aabbcc",
            "color_bg": "#f7f7f7",
            "color_surface": "#eeeeee",
            "color_text": "#111111",
            "color_muted": "#666666",
        },
        follow_redirects=True,
    )
    assert r.status_code == 200
    assert "Settings saved." in r.text
    assert 'name="color_primary"' in r.text and "#112233" in r.text
    assert 'id="palette-preview"' in r.text

    css = client.get("/branding.css").text
    assert "--brand:#112233" in css
    assert "--brand-dark:#0a1520" in css
    assert "--bg:#f7f7f7" in css
    assert "--ink:#111111" in css
    # Only safe hex values are emitted — no arbitrary CSS.
    assert "url(" not in css and "expression" not in css and "<" not in css
    for line in css.splitlines():
        if line.strip().startswith("--") and ":" in line:
            value = line.split(":", 1)[1].rstrip(";")
            assert value.startswith("#") and len(value) == 7

    # Public and admin pages both load the stylesheet
    assert "/branding.css" in client.get("/").text
    assert "/branding.css" in client.get("/admin").text

    # Invalid colour is rejected
    bad = client.post(
        "/admin/settings",
        data={"csrf_token": t, "color_primary": "red; } body{background:url(x)}"},
        follow_redirects=True,
    )
    assert bad.status_code == 400
    assert "hexadecimal" in bad.text
    # Previous valid value is unchanged
    assert "--brand:#112233" in client.get("/branding.css").text

    # Reset to defaults
    reset = client.post(
        "/admin/settings",
        data={
            "csrf_token": t,
            "color_primary": "#2563eb",
            "color_secondary": "#1d4ed8",
            "color_accent": "#38bdf8",
            "color_bg": "#ffffff",
            "color_surface": "#f3f6fb",
            "color_text": "#0b1b3a",
            "color_muted": "#5a6a85",
        },
        follow_redirects=True,
    )
    assert reset.status_code == 200
    assert "--brand:#2563eb" in client.get("/branding.css").text
    assert "--bg:#ffffff" in client.get("/branding.css").text


def _submit_inquiry(c, name="Ada", email="ada@example.com", message="Please build a website for us."):
    page = c.get("/contact")
    return c.post(
        "/contact",
        data={"name": name, "email": email, "phone": "256700000001",
              "service_interest": "Websites", "message": message,
              "csrf_token": token(page.text)},
        follow_redirects=False,
    )


def test_email_notifications_configured_disabled_and_failures(client, monkeypatch):
    from app import config
    from app.database import SessionLocal
    from app.models import Inquiry
    from app.email_service import smtp_status
    from sqlalchemy import delete

    # Earlier tests in this module also submit inquiries from the TestClient IP.
    # Clear them so this test is not blocked by the hourly rate limit.
    with SessionLocal() as db:
        db.execute(delete(Inquiry))
        db.commit()

    # Unconfigured: inquiry is saved, email is skipped, password never appears.
    assert smtp_status()["configured"] is False
    login(client)
    settings = client.get("/admin/settings").text
    assert "SMTP is not configured" in settings
    assert "SOFTEQ_SMTP_PASSWORD" not in settings

    r = _submit_inquiry(client, name="NoMail")
    assert r.status_code == 303
    with SessionLocal() as db:
        item = db.query(Inquiry).filter_by(name="NoMail").one()
        assert item.email_admin_status == "skipped"
        assert "not configured" in item.email_error

    # Configure SMTP via the config module (credentials stay out of the database).
    monkeypatch.setattr(config, "SMTP_HOST", "smtp.example.com")
    monkeypatch.setattr(config, "SMTP_FROM_EMAIL", "hello@example.com")
    monkeypatch.setattr(config, "SMTP_FROM_NAME", "SofTeq Studio")
    monkeypatch.setattr(config, "SMTP_ENCRYPTION", "starttls")
    assert smtp_status()["configured"] is True
    assert "password" not in str(smtp_status()).lower()

    sent = []

    def fake_send(message):
        sent.append({
            "to": message["To"],
            "subject": message["Subject"],
            "body": message.get_content(),
        })

    monkeypatch.setattr("app.email_service._send_message", fake_send)

    # Admin notification + customer confirmation.
    t = admin_token(client)
    client.post("/admin/settings", data={
        "csrf_token": t,
        "email_notify_to": "owner@example.com",
        "email_notify_admin": "on",
        "email_confirm_customer": "on",
    }, follow_redirects=True)

    r = _submit_inquiry(client, name="WithMail", email="client@example.com")
    assert r.status_code == 303
    assert len(sent) == 2
    admin_mail = next(m for m in sent if m["to"] == "owner@example.com")
    customer_mail = next(m for m in sent if m["to"] == "client@example.com")
    assert "WithMail" in admin_mail["body"]
    assert "client@example.com" in admin_mail["body"]
    assert "/admin/inquiries/" in admin_mail["body"]
    assert "received your inquiry" in customer_mail["body"].lower()
    with SessionLocal() as db:
        item = db.query(Inquiry).filter_by(name="WithMail").one()
        assert item.email_admin_status == "sent"
        assert item.email_customer_status == "sent"
        # A second call does not duplicate.
        from app.email_service import send_inquiry_emails
        send_inquiry_emails(item.id)
    assert len(sent) == 2

    # Disabled notifications send nothing new.
    client.post("/admin/settings", data={
        "csrf_token": t,
        "email_notify_to": "owner@example.com",
    }, follow_redirects=True)
    before = len(sent)
    r = _submit_inquiry(client, name="Silent")
    assert r.status_code == 303
    assert len(sent) == before
    with SessionLocal() as db:
        item = db.query(Inquiry).filter_by(name="Silent").one()
        assert item.email_admin_status == "disabled"

    # Invalid recipient is recorded as a failure and the inquiry is still saved.
    from app.models import SiteSetting
    with SessionLocal() as db:
        row = db.get(SiteSetting, "email_notify_to")
        row.value = "not-an-email"
        notify = db.get(SiteSetting, "email_notify_admin")
        if notify:
            notify.value = "1"
        db.commit()
    r = _submit_inquiry(client, name="BadRecipient")
    assert r.status_code == 303
    with SessionLocal() as db:
        item = db.query(Inquiry).filter_by(name="BadRecipient").one()
        assert item.id
        assert item.email_admin_status == "failed"
        assert "valid email" in item.email_error
        # Restore a valid recipient for the remaining cases.
        db.get(SiteSetting, "email_notify_to").value = "owner@example.com"
        db.commit()

    # SMTP failure does not lose the inquiry.
    def boom(_message):
        raise OSError("connection refused")

    monkeypatch.setattr("app.email_service._send_message", boom)
    client.post("/admin/settings", data={
        "csrf_token": t,
        "email_notify_to": "owner@example.com",
        "email_notify_admin": "on",
    }, follow_redirects=True)
    r = _submit_inquiry(client, name="Fails")
    assert r.status_code == 303
    with SessionLocal() as db:
        item = db.query(Inquiry).filter_by(name="Fails").one()
        assert item.message
        assert item.email_admin_status == "failed"
        assert "OSError" in item.email_error

    # Test email endpoint reports success and failure without exposing secrets.
    monkeypatch.setattr("app.email_service._send_message", fake_send)
    ok = client.post("/admin/settings/test-email", data={
        "csrf_token": t, "test_recipient": "owner@example.com",
    }, follow_redirects=True)
    assert "Test email sent" in ok.text
    monkeypatch.setattr("app.email_service._send_message", boom)
    bad = client.post("/admin/settings/test-email", data={
        "csrf_token": t, "test_recipient": "owner@example.com",
    }, follow_redirects=True)
    assert "Delivery failed" in bad.text
    assert "password" not in bad.text.lower() or "credentials" in bad.text.lower()


def test_analytics_ids_tracking_privacy_and_dashboard(client):
    from app.database import SessionLocal
    from app.models import PageView, Inquiry
    from sqlalchemy import delete

    # Keep this test independent of the inquiry rate limit used by earlier tests.
    with SessionLocal() as db:
        db.execute(delete(Inquiry))
        db.execute(delete(PageView))
        db.commit()

    login(client)
    t = admin_token(client)

    # Invalid IDs are rejected and cannot inject script.
    bad = client.post("/admin/settings", data={
        "csrf_token": t,
        "ga4_measurement_id": "G-AB');alert(1)",
        "meta_pixel_id": "123<script>",
    }, follow_redirects=True)
    assert bad.status_code == 400
    assert "Google Analytics" in bad.text or "Meta Pixel" in bad.text

    # Nothing is loaded when unconfigured.
    home = client.get("/").text
    assert "googletagmanager" not in home
    assert "fbevents" not in home
    assert "data-ga4" not in home
    assert "data-pixel" not in home
    assert 'id="consent"' not in home

    # Valid IDs are saved and exposed only as data attributes.
    saved = client.post("/admin/settings", data={
        "csrf_token": t,
        "ga4_measurement_id": "g-abc12345",
        "meta_pixel_id": "1234567890",
    }, follow_redirects=True)
    assert saved.status_code == 200
    home = client.get("/")
    assert 'data-ga4="G-ABC12345"' in home.text
    assert 'data-pixel="1234567890"' in home.text
    assert "googletagmanager.com/gtag" not in home.text  # not loaded until consent
    assert "fbevents.js" not in home.text
    assert 'id="consent"' in home.text
    assert "googletagmanager.com" in home.headers["content-security-policy"]
    assert "connect.facebook.net" in home.headers["content-security-policy"]

    # First-party page view: path only, no IP, no query string.
    client.get("/about?ref=secret@example.com")
    with SessionLocal() as db:
        views = db.query(PageView).all()
        assert views
        assert all(v.path.split("?")[0] == v.path for v in views)
        assert not any("secret" in v.path for v in views)
        assert not any(getattr(v, "ip", None) for v in views)
        about = [v for v in views if v.path == "/about"]
        assert about
        assert about[0].visitor_key

    # Admin pages are not recorded.
    before = len(views)
    client.get("/admin")
    with SessionLocal() as db:
        assert db.query(PageView).count() == before or db.query(PageView).filter(PageView.path.like("/admin%")).count() == 0

    # Dashboard, conversion and date range.
    page = client.get("/contact")
    client.post("/contact", data={
        "name": "Analyst", "email": "analyst@example.com", "service_interest": "Automation",
        "message": "Please tell me about automation for my shop.",
        "csrf_token": token(page.text),
    }, follow_redirects=False)
    dash = client.get("/admin/analytics?range=7")
    assert dash.status_code == 200
    assert "Page views" in dash.text
    assert "Inquiry conversion" in dash.text
    assert "Automation" in dash.text
    assert "Google Analytics 4" in dash.text and "G-ABC12345" in dash.text

    # Empty range in the future shows the empty state.
    empty = client.get("/admin/analytics?start=2099-01-01&end=2099-01-02")
    assert "No analytics yet" in empty.text or "No page views" in empty.text

    # Clear tracking IDs so later tests see the default strict policy.
    client.post("/admin/settings", data={
        "csrf_token": t, "ga4_measurement_id": "", "meta_pixel_id": "",
    }, follow_redirects=True)
    with SessionLocal() as db:
        db.execute(delete(PageView))
        db.execute(delete(Inquiry).where(Inquiry.name == "Analyst"))
        db.commit()
