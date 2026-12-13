"""Editable website settings.

Each entry drives both the defaults used by the public site and the form shown
in Administration > Settings, so adding a setting here is all that is needed.
"""
from typing import Dict, List

from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import SiteSetting


def _d(key, label, group, kind="text", default="", help=""):
    return {"key": key, "label": label, "group": group, "type": kind, "default": default, "help": help}


SETTING_DEFS: List[Dict] = [
    # Brand
    _d("site_name", "Business name", "Brand", default="SofTeq Studio"),
    _d("tagline", "Tagline", "Brand", default="Websites, business systems and automation for growing businesses"),
    _d("footer_note", "Footer note", "Brand", "textarea", "", "Optional short text shown in the footer."),
    _d("logo_path", "Logo", "Brand", "image", "",
       "PNG, JPG or WebP. Shown in the header and footer. Leave empty to keep the default mark. Max 2 MB."),
    _d("favicon_path", "Favicon", "Brand", "image", "",
       "Square PNG, JPG or WebP recommended. Used as the browser tab icon. Leave empty for the default. Max 512 KB."),
    # Brand colours
    _d("color_primary", "Primary brand colour", "Brand colours", "color", "#2563eb",
       "Buttons, links and active navigation. Use a colour that works with white or dark text."),
    _d("color_secondary", "Secondary brand colour", "Brand colours", "color", "#1d4ed8",
       "Hover and darker states of the primary colour."),
    _d("color_accent", "Accent colour", "Brand colours", "color", "#38bdf8",
       "Highlights, focus rings and secondary badges."),
    _d("color_bg", "Page background", "Brand colours", "color", "#ffffff",
       "Main page background."),
    _d("color_surface", "Surface / card background", "Brand colours", "color", "#f3f6fb",
       "Cards, alternating sections and form panels."),
    _d("color_text", "Main text colour", "Brand colours", "color", "#0b1b3a",
       "Headings and primary body text."),
    _d("color_muted", "Muted text colour", "Brand colours", "color", "#5a6a85",
       "Secondary text, hints and captions."),
    # Email
    _d("email_notify_to", "Notification recipient", "Email", "email", "",
       "Address that receives a copy of each new inquiry. Required for admin notifications."),
    _d("email_notify_admin", "Email the administrator about new inquiries", "Email", "bool", "1",
       "Sends a notification when the contact form is submitted."),
    _d("email_confirm_customer", "Send the customer a confirmation email", "Email", "bool", "0",
       "Replies to the customer confirming their inquiry was received."),
    # Analytics
    _d("ga4_measurement_id", "Google Analytics 4 measurement ID", "Analytics", "text", "",
       "Format G-XXXXXXXX. Leave empty to disable. The script loads only after a visitor accepts analytics cookies."),
    _d("meta_pixel_id", "Meta Pixel ID", "Analytics", "text", "",
       "Numeric Pixel ID. Leave empty to disable. Loads only after consent. PageView and a Lead event on the thank-you page."),
    # Homepage
    _d("hero_title", "Hero headline", "Homepage", default="Software that helps your business grow"),
    _d(
        "hero_subtitle", "Hero text", "Homepage", "textarea",
        "SofTeq Studio designs and builds websites, business systems, automation and custom software for growing businesses.",
    ),
    _d("hero_cta_primary", "Primary button label", "Homepage", default="Get a free quote"),
    _d("hero_cta_secondary", "Secondary button label", "Homepage", default="See our work"),
    # About
    _d("about_headline", "About headline", "About page", default="A practical digital partner for growing businesses"),
    _d(
        "about_body", "About text", "About page", "textarea",
        "SofTeq Studio is a digital services studio. We design and build websites, business systems, automation and custom software that help small and growing businesses work faster, look professional and reach more customers.\n\nWe keep things practical: a clear scope, honest pricing in Ugandan shillings, and software you can manage yourself without needing a developer for every small change.",
        "Separate paragraphs with a blank line.",
    ),
    _d(
        "about_mission", "Mission statement", "About page", "textarea",
        "To make professional software affordable and easy to understand for every business we work with.",
    ),
    # Contact
    _d("contact_intro", "Contact page intro", "Contact & WhatsApp", "textarea",
       "Tell us about your project and we will reply with a clear plan and price."),
    _d("contact_email", "Email address", "Contact & WhatsApp", "email"),
    _d("contact_phone", "Phone number", "Contact & WhatsApp", "tel"),
    _d("whatsapp_number", "WhatsApp number", "Contact & WhatsApp", "tel", "",
       "Country code + number, digits only (example: 2567XXXXXXXX). The WhatsApp button stays hidden until this is set."),
    _d("whatsapp_message", "WhatsApp pre-filled message", "Contact & WhatsApp", "text",
       "Hello, I would like to discuss a project."),
    _d("address", "Address / location", "Contact & WhatsApp"),
    _d("business_hours", "Business hours", "Contact & WhatsApp"),
    # Social
    _d("social_facebook", "Facebook URL", "Social media", "url"),
    _d("social_instagram", "Instagram URL", "Social media", "url"),
    _d("social_linkedin", "LinkedIn URL", "Social media", "url"),
    _d("social_x", "X (Twitter) URL", "Social media", "url"),
    _d("social_github", "GitHub URL", "Social media", "url"),
    # SEO
    _d("seo_default_title", "Default page title", "Search engines (SEO)", default="SofTeq Studio | Website development, business systems & automation"),
    _d("seo_default_description", "Default meta description", "Search engines (SEO)", "textarea",
       "SofTeq Studio builds professional websites, business systems, automation and custom software for growing businesses. Request a quote today.",
       "Aim for 150-160 characters."),
    # Business
    _d("revenue_goal_ugx", "Revenue goal (UGX)", "Business goals", "number", "100000",
       "Shown on the dashboard. Revenue is counted from inquiries marked Won with a value."),
]

SETTING_KEYS = {d["key"] for d in SETTING_DEFS}
DEFAULTS = {d["key"]: d["default"] for d in SETTING_DEFS}
SETTING_GROUPS: List[str] = []
for _def in SETTING_DEFS:
    if _def["group"] not in SETTING_GROUPS:
        SETTING_GROUPS.append(_def["group"])


def get_site_settings(db: Session) -> Dict[str, str]:
    data = dict(DEFAULTS)
    for row in db.scalars(select(SiteSetting)).all():
        if row.key in DEFAULTS:
            data[row.key] = row.value
    return data


def save_site_settings(db: Session, values: Dict[str, str]) -> None:
    existing = {row.key: row for row in db.scalars(select(SiteSetting)).all()}
    for key, value in values.items():
        if key not in SETTING_KEYS:
            continue
        if key in existing:
            existing[key].value = value
        else:
            db.add(SiteSetting(key=key, value=value))
