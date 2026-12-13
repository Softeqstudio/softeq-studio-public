"""First-run data: the administrator account and starter services/packages."""
import secrets

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from . import config
from .models import AdminUser, Package, Service, SiteSetting
from .security import hash_password, password_problems

SERVICES = [
    dict(
        title="Website Development",
        slug="website-development",
        icon="globe",
        short_description="Fast, mobile-friendly websites that present your business professionally and bring in enquiries.",
        description="Your website is often the first impression a customer has of your business. We design and build clean, fast websites that work on every phone, tablet and computer, and make it easy for customers to contact you or message you on WhatsApp.\n\nEvery site is built so that you can update text, images and prices yourself, without paying a developer for each small change.",
        features="Custom responsive design\nContact forms and WhatsApp integration\nSearch-engine-friendly structure\nEasy content updates\nDomain and hosting guidance",
    ),
    dict(
        title="Business Systems",
        slug="business-systems",
        icon="database",
        short_description="Web-based systems to manage customers, sales, stock, bookings and reports in one place.",
        description="Replace scattered notebooks and spreadsheets with a single secure system built around how your business actually works. Staff log in from any device and you see what is happening in your business at any time.\n\nWe start with the most painful problem and grow the system as your business grows.",
        features="Customer and sales records\nInventory and stock tracking\nStaff accounts with different access levels\nReports and exports\nSecure online access",
    ),
    dict(
        title="Automation",
        slug="automation",
        icon="zap",
        short_description="Remove repetitive manual work with automatic reports, notifications and document generation.",
        description="If someone in your team copies the same information between files every day, it can probably be automated. We connect your tools and build small programs that handle the repetitive work reliably, so your team can focus on customers.",
        features="Automatic reports and summaries\nInvoice and document generation\nEmail and message notifications\nData import and clean-up\nScheduled tasks",
    ),
    dict(
        title="Custom Software",
        slug="custom-software",
        icon="code",
        short_description="Tailor-made applications built around the way your business works.",
        description="When off-the-shelf software does not fit, we design and build software that does. We work in small, visible steps so you can see progress early and steer the result.",
        features="Requirements workshop\nWeb and mobile-friendly applications\nIntegration with existing tools\nTesting and documentation\nOngoing support",
    ),
]

# Starter packages are created as DRAFTS with illustrative prices.
# Review and edit them in Administration > Pricing before publishing.
PACKAGES = [
    dict(
        name="Starter Website",
        slug="starter-website",
        description="A simple, professional website to get your business online.",
        price_ugx=100000,
        price_prefix="From",
        price_note="one-time",
        features="Up to 3 pages\nMobile-friendly design\nContact form and WhatsApp button\nBasic search-engine setup",
        is_popular=False,
    ),
    dict(
        name="Business Website",
        slug="business-website",
        description="A complete website with services, portfolio and content you can manage yourself.",
        price_ugx=None,
        price_prefix="",
        price_note="",
        features="Everything in Starter\nServices and portfolio pages\nAdministration portal\nInquiry management",
        is_popular=True,
    ),
    dict(
        name="Custom System",
        slug="custom-system",
        description="Business systems, automation and custom software built to your requirements.",
        price_ugx=None,
        price_prefix="",
        price_note="",
        features="Requirements workshop\nTailor-made features\nStaff accounts and reports\nTraining and support",
        is_popular=False,
    ),
]


def ensure_admin(db: Session) -> None:
    if db.scalar(select(func.count()).select_from(AdminUser)):
        return
    username = config.ADMIN_USERNAME
    password = config.ADMIN_PASSWORD
    generated = not password
    if generated:
        password = secrets.token_urlsafe(12)
    elif config.IS_PRODUCTION and password_problems(password):
        raise RuntimeError(
            "SOFTEQ_ADMIN_PASSWORD is too weak: " + " ".join(password_problems(password))
        )
    db.add(
        AdminUser(
            username=username,
            display_name="Administrator",
            password_hash=hash_password(password),
            must_change_password=generated,
        )
    )
    db.commit()
    if generated:
        print("\n" + "=" * 62)
        print(" SofTeq Studio: initial administrator account created")
        print(f"   Username: {username}")
        print(f"   Password: {password}")
        print(" Sign in at /admin/login and change the password immediately.")
        print("=" * 62 + "\n")
    else:
        print(f"SofTeq Studio: administrator '{username}' created from environment.")


def seed_content(db: Session) -> None:
    """Add starter services and draft packages once (never again after deletion)."""
    if db.get(SiteSetting, "_seeded"):
        return
    if not db.scalar(select(func.count()).select_from(Service)):
        for order, item in enumerate(SERVICES):
            db.add(Service(sort_order=order, status="published", **item))
        db.flush()
    if not db.scalar(select(func.count()).select_from(Package)):
        for order, item in enumerate(PACKAGES):
            db.add(Package(sort_order=order, status="draft", **item))
    db.add(SiteSetting(key="_seeded", value="1"))
    db.commit()
