"""Public website: pages, portfolio, contact form, sitemap and robots."""
from datetime import timedelta
from xml.sax.saxutils import escape as xml_escape

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload

from .. import config
from ..categories import build_tree, descendant_ids, only_published
from ..database import get_db
from ..deps import csrf_protect
from ..models import Category, Inquiry, Package, Project, ProjectImage, Service, Testimonial, utcnow
from ..settings_defs import get_site_settings
from ..branding import branding_css
from ..email_service import send_inquiry_emails
from ..templating import render
from ..utils import clean, client_ip, digits_only, is_email

router = APIRouter()
PAGE_SIZE = 9


@router.get("/branding.css")
def branding_stylesheet(db: Session = Depends(get_db)):
    """Dynamic CSS variables for the configured brand palette.

    Only validated #RRGGBB values are emitted. Cache is short so changes appear
    quickly; the query string version also changes when the palette changes.
    """
    css = branding_css(get_site_settings(db))
    return Response(
        css,
        media_type="text/css; charset=utf-8",
        headers={"Cache-Control": "public, max-age=60"},
    )


# --- query helpers ----------------------------------------------------------
def _services(db: Session):
    return db.scalars(
        select(Service).where(Service.status == "published").order_by(Service.sort_order, Service.id)
    ).all()


def _packages(db: Session):
    return db.scalars(
        select(Package).where(Package.status == "published").order_by(Package.sort_order, Package.id)
    ).all()


def _testimonials(db: Session, limit=None):
    stmt = select(Testimonial).where(Testimonial.status == "published").order_by(
        Testimonial.sort_order, Testimonial.id
    )
    if limit:
        stmt = stmt.limit(limit)
    return db.scalars(stmt).all()


def _project_stmt():
    return (
        select(Project)
        .where(Project.status == "published")
        .options(selectinload(Project.images), joinedload(Project.category))
        .order_by(Project.is_featured.desc(), Project.sort_order, Project.published_at.desc(), Project.id.desc())
    )


# --- pages ------------------------------------------------------------------
@router.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    site = get_site_settings(db)
    projects = db.scalars(_project_stmt().limit(6)).all()
    jsonld = {
        "@context": "https://schema.org",
        "@type": "ProfessionalService",
        "name": site["site_name"],
        "url": config.SITE_URL,
        "description": site["seo_default_description"],
    }
    if site["contact_email"]:
        jsonld["email"] = site["contact_email"]
    if site["contact_phone"]:
        jsonld["telephone"] = site["contact_phone"]
    if site["address"]:
        jsonld["address"] = site["address"]
    return render(
        request, "public/home.html", db, site=site, services=_services(db), projects=projects,
        packages=_packages(db), testimonials=_testimonials(db, 3), jsonld=jsonld,
        seo={"path": "/"},
    )


@router.get("/services")
def services_page(request: Request, db: Session = Depends(get_db)):
    return render(
        request, "public/services.html", db, services=_services(db),
        seo={"title": "Services", "path": "/services",
             "description": "Website development, business systems, automation and custom software from SofTeq Studio."},
    )


@router.get("/services/{slug}")
def service_detail(slug: str, request: Request, db: Session = Depends(get_db)):
    service = db.scalar(select(Service).where(Service.slug == slug, Service.status == "published"))
    if service is None:
        raise HTTPException(status_code=404)
    packages = [p for p in _packages(db) if p.service_id == service.id]
    others = [s for s in _services(db) if s.id != service.id]
    return render(
        request, "public/service_detail.html", db, service=service, packages=packages, others=others,
        seo={"title": service.title, "path": f"/services/{service.slug}",
             "description": service.short_description},
    )


@router.get("/portfolio")
def portfolio(request: Request, category: str = "", page: int = 1, db: Session = Depends(get_db)):
    all_cats = db.scalars(select(Category)).all()
    visible = only_published(all_cats)
    tree = build_tree(visible)
    selected = next((c for c in visible if c.slug == category), None)

    stmt = _project_stmt()
    count_stmt = select(func.count()).select_from(Project).where(Project.status == "published")
    if selected:
        ids = descendant_ids(all_cats, selected.id)
        stmt = stmt.where(Project.category_id.in_(ids))
        count_stmt = count_stmt.where(Project.category_id.in_(ids))
    total = db.scalar(count_stmt) or 0
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, page), pages)
    projects = db.scalars(stmt.offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)).all()
    title = f"{selected.name} projects" if selected else "Portfolio"
    return render(
        request, "public/portfolio.html", db, projects=projects, tree=tree, selected=selected,
        page=page, pages=pages, total=total,
        seo={"title": title, "path": "/portfolio" + (f"?category={selected.slug}" if selected else ""),
             "description": "Recent websites, systems and software built by SofTeq Studio."},
    )


@router.get("/portfolio/{slug}")
def project_detail(slug: str, request: Request, db: Session = Depends(get_db)):
    project = db.scalar(
        select(Project).where(Project.slug == slug).options(
            selectinload(Project.images), selectinload(Project.groups), joinedload(Project.category)
        )
    )
    is_admin_preview = bool(request.session.get("admin_id"))
    if project is None or (not project.is_published and not is_admin_preview):
        raise HTTPException(status_code=404)

    sections = [{"group": None, "images": [i for i in project.images if i.group_id is None]}]
    sections += [
        {"group": g, "images": [i for i in project.images if i.group_id == g.id]}
        for g in project.groups
    ]
    sections = [s for s in sections if s["images"]]

    related = []
    if project.category_id:
        related = db.scalars(
            _project_stmt().where(Project.category_id == project.category_id, Project.id != project.id).limit(3)
        ).all()
    cover = project.cover_image
    return render(
        request, "public/project_detail.html", db, project=project, sections=sections,
        related=related, is_preview=not project.is_published,
        seo={
            "title": project.seo_title or project.title,
            "path": f"/portfolio/{project.slug}",
            "description": project.seo_description or project.summary,
            "image": cover.media.url if cover else "",
            "noindex": not project.is_published,
        },
    )


@router.get("/pricing")
def pricing(request: Request, db: Session = Depends(get_db)):
    return render(
        request, "public/pricing.html", db, packages=_packages(db),
        seo={"title": "Pricing", "path": "/pricing",
             "description": "Clear packages and prices in Ugandan shillings for websites, systems and automation."},
    )


@router.get("/about")
def about(request: Request, db: Session = Depends(get_db)):
    return render(
        request, "public/about.html", db, testimonials=_testimonials(db, 6),
        seo={"title": "About us", "path": "/about"},
    )


# --- contact ----------------------------------------------------------------
def _contact_context(db: Session, **extra):
    return dict(services=_services(db), **extra)


@router.get("/contact")
def contact(request: Request, package: str = "", service: str = "", db: Session = Depends(get_db)):
    form = {}
    pkg = db.scalar(select(Package).where(Package.slug == package, Package.status == "published")) if package else None
    svc = db.scalar(select(Service).where(Service.slug == service, Service.status == "published")) if service else None
    if pkg:
        form["service_interest"] = f"Package: {pkg.name}"
        form["message"] = f"Hello, I am interested in the {pkg.name} package."
    elif svc:
        form["service_interest"] = svc.title
    return render(
        request, "public/contact.html", db,
        **_contact_context(db, form=form, errors=[]),
        seo={"title": "Contact us", "path": "/contact",
             "description": "Request a quote or ask a question. We reply with a clear plan and price."},
    )


@router.post("/contact", dependencies=[Depends(csrf_protect)])
def contact_submit(
    request: Request,
    background: BackgroundTasks,
    name: str = Form(""),
    email: str = Form(""),
    phone: str = Form(""),
    service_interest: str = Form(""),
    budget: str = Form(""),
    message: str = Form(""),
    website: str = Form(""),  # honeypot: real visitors never see or fill this
    db: Session = Depends(get_db),
):
    if website.strip():
        return RedirectResponse("/contact/thanks", status_code=303)  # silently drop bots

    form = {
        "name": clean(name, 120), "email": clean(email, 200), "phone": clean(phone, 40),
        "service_interest": clean(service_interest, 200), "budget": clean(budget, 80),
        "message": clean(message, 4000, multiline=True),
    }
    errors = []
    if len(form["name"]) < 2:
        errors.append("Please enter your name.")
    if not form["email"] and not digits_only(form["phone"]):
        errors.append("Please give an email address or a phone number so we can reply.")
    if form["email"] and not is_email(form["email"]):
        errors.append("That email address does not look right.")
    if form["phone"] and not (7 <= len(digits_only(form["phone"])) <= 15):
        errors.append("That phone number does not look right.")
    if len(form["message"]) < 10:
        errors.append("Please tell us a little about what you need (at least 10 characters).")

    ip = client_ip(request)
    recent = db.scalar(
        select(func.count()).select_from(Inquiry).where(
            Inquiry.ip == ip, Inquiry.created_at >= utcnow() - timedelta(hours=1)
        )
    ) or 0
    if recent >= config.INQUIRY_MAX_PER_HOUR:
        errors = ["You have sent several messages recently. Please wait a while or contact us on WhatsApp."]

    if errors:
        return render(
            request, "public/contact.html", db, status_code=429 if recent >= config.INQUIRY_MAX_PER_HOUR else 400,
            **_contact_context(db, form=form, errors=errors),
            seo={"title": "Contact us", "path": "/contact", "noindex": True},
        )
    inquiry = Inquiry(ip=ip, **form)
    db.add(inquiry)
    db.commit()
    db.refresh(inquiry)
    background.add_task(send_inquiry_emails, inquiry.id)
    return RedirectResponse("/contact/thanks", status_code=303)


@router.get("/contact/thanks")
def contact_thanks(request: Request, db: Session = Depends(get_db)):
    return render(
        request, "public/contact_thanks.html", db,
        seo={"title": "Message received", "path": "/contact/thanks", "noindex": True},
    )


# --- SEO files --------------------------------------------------------------
@router.get("/robots.txt", response_class=PlainTextResponse)
def robots():
    return f"User-agent: *\nDisallow: /admin\nDisallow: /contact/thanks\nSitemap: {config.SITE_URL}/sitemap.xml\n"


@router.get("/sitemap.xml")
def sitemap(db: Session = Depends(get_db)):
    urls = [(p, None) for p in ("/", "/services", "/portfolio", "/pricing", "/about", "/contact")]
    for s in _services(db):
        urls.append((f"/services/{s.slug}", s.updated_at))
    for p in db.scalars(select(Project).where(Project.status == "published")).all():
        urls.append((f"/portfolio/{p.slug}", p.updated_at))
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for path, updated in urls:
        body.append("<url><loc>%s</loc>%s</url>" % (
            xml_escape(config.SITE_URL + path),
            f"<lastmod>{updated:%Y-%m-%d}</lastmod>" if updated else "",
        ))
    body.append("</urlset>")
    return Response("\n".join(body), media_type="application/xml")


@router.get("/healthz", response_class=PlainTextResponse)
def healthz(db: Session = Depends(get_db)):
    db.execute(select(1))
    return "ok"
