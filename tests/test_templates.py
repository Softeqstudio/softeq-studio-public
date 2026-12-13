"""Template checks that need only Jinja2: every template compiles, and key pages render."""
from pathlib import Path
from types import SimpleNamespace as NS

import jinja2
import pytest

from app.template_helpers import register_helpers

TEMPLATES = Path(__file__).resolve().parent.parent / "app" / "templates"


class Site(dict):
    def __missing__(self, key):
        return ""


def make_env():
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(str(TEMPLATES)), autoescape=True)
    register_helpers(env)
    return env


SITE = Site(site_name="SofTeq Studio", tagline="Tagline", whatsapp_number="256700000001",
            seo_default_title="Default title", seo_default_description="Default description",
            hero_title="Hero", hero_subtitle="Sub", hero_cta_primary="Quote", hero_cta_secondary="Work",
            about_headline="About", about_body="Para one\n\nPara two", about_mission="Mission",
            contact_intro="Intro", revenue_goal_ugx="100000")

BASE_CTX = dict(site=SITE, csrf_token=lambda: "tok", flashes=[], current_path="/", seo={"title": "T"},
                admin=NS(username="owner", display_name="Owner", must_change_password=False),
                new_inquiries=2)


def all_templates():
    return sorted(str(p.relative_to(TEMPLATES)).replace("\\", "/") for p in TEMPLATES.rglob("*.html"))


@pytest.mark.parametrize("name", all_templates())
def test_template_compiles(name):
    make_env().get_template(name)


def render(name, **ctx):
    return make_env().get_template(name).render(**{**BASE_CTX, **ctx})


def service(i=1):
    return NS(id=i, slug=f"svc-{i}", title=f"Service {i}", icon="globe", short_description="Short",
              description="Long\n\nText", feature_list=["A", "B"], status="published")


def package(popular=False, price=100000):
    return NS(id=1, slug="starter", name="Starter", description="D", price_ugx=price, price_prefix="From",
              price_note="one-time", feature_list=["x"], is_popular=popular, cta_label="Go", status="published",
              service=None, service_id=None)


def project():
    media = NS(url="/media/a.jpg", thumb_url="/media/a_thumb.jpg", alt_text="", original_name="a.jpg")
    img = NS(id=1, media=media, caption="Cap", group_id=None, is_cover=True)
    return NS(id=1, slug="proj", title="Proj <b>", summary="Sum", description="Desc", client_name="Client",
              project_url="https://example.com", completed_on=None, tag_list=["FastAPI"], category=None,
              cover_image=img, images=[img], is_published=True, is_featured=False, status="published",
              seo_title="", seo_description="", category_id=None)


def test_home_renders_with_content_and_escapes():
    html = render("public/home.html", services=[service()], projects=[project()], packages=[package(True)],
                  testimonials=[NS(rating=5, quote="Great", author_name="Ann", author_role="", company="")],
                  jsonld={"@type": "ProfessionalService"})
    assert "Service 1" in html and "UGX 100,000" in html and "wa.me/256700000001" in html
    assert "Proj &lt;b&gt;" in html and "Proj <b>" not in html


def test_home_renders_when_empty():
    html = render("public/home.html", services=[], projects=[], packages=[], testimonials=[], jsonld={})
    assert "Software" not in "" and "Hero" in html


def test_project_detail_gallery_and_preview_bar():
    p = project()
    html = render("public/project_detail.html", project=p, related=[], is_preview=True,
                  sections=[{"group": NS(name="Homepage", description="d"), "images": p.images}])
    assert "Draft preview" in html and "Homepage" in html and "data-lightbox" in html


def test_contact_and_misc_public_pages():
    assert "csrf_token" in render("public/contact.html", services=[service()], form={}, errors=["Oops"])
    assert "Custom quote" in render("public/pricing.html", packages=[package(price=None)])
    assert "Page not found" in render("public/error.html", code=404, title="Page not found", text="x")
    render("public/services.html", services=[service()])
    render("public/service_detail.html", service=service(), packages=[], others=[service(2)])
    render("public/about.html", testimonials=[])
    render("public/contact_thanks.html")
    render("public/portfolio.html", projects=[project()], tree=[], selected=None, page=1, pages=1, total=1)


def test_admin_pages_render():
    render("admin/login.html", next="/admin", error="Bad", username="x")
    render("admin/account.html", errors=[])
    stats = dict(inquiries_new=1, inquiries_30d=2, projects_published=3, projects_draft=1, services=4,
                 packages=3, media_files=5, media_bytes=2048, testimonials=0, won=0, images=2,
                 inquiries_total=3)
    html = render("admin/dashboard.html", stats=stats, goal=100000, revenue=0, progress=0,
                  recent_inquiries=[], recent_activity=[],
                  chart=[dict(x=12, y=100, h=0, value=0, label="now")])
    assert "Business goal" in html and "UGX 100,000" in html
    render("admin/projects.html", projects=[project()], q="", status="", category=None, categories=[],
           statuses=[("draft", "Draft"), ("published", "Published")])
    render("admin/project_form.html", project=None, form={}, errors=[], categories=[],
           statuses=[("draft", "Draft")])
    render("admin/project_form.html", project=project(), form={}, errors=[], categories=[],
           statuses=[("draft", "Draft")])
    render("admin/settings.html", values=SITE, groups=["Brand"], errors=[],
           defs=[dict(key="site_name", label="Name", group="Brand", type="text", help="")])
    render("admin/inquiries.html", items=[], q="", status="", page=1, pages=1, total=0, statuses=[])
    render("admin/activity.html", items=[], entity="", entities=[], page=1, pages=1, total=0)
    render("admin/media.html", items=[], usage={}, q="", page=1, pages=1, total=0, max_mb=8)


def test_project_images_page_renders_groups_and_cards():
    p = project()
    p.groups = [NS(id=7, name="Screens", description="")]
    zones = [{"group": None, "images": p.images}, {"group": p.groups[0], "images": []}]
    html = render("admin/project_images.html", project=p, zones=zones, library=[], max_mb=8)
    assert 'data-zone' in html and 'data-group-id="7"' in html and "Make cover" not in html
