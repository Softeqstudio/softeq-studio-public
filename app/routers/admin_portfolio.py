"""Portfolio projects: details, image groups, uploads, ordering and publishing."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session, joinedload, selectinload
from starlette.datastructures import UploadFile

from .. import config
from ..activity import log_activity
from ..categories import build_tree, flatten
from ..crud_helpers import OrderIn, apply_order, get_or_404, unique_slug
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..media_service import store_media
from ..media_utils import UploadError
from ..models import (
    AdminUser, Category, ImageGroup, Media, Project, ProjectImage, PUBLISH_STATUSES, utcnow,
)
from ..security import safe_next
from ..templating import render
from ..utils import clean, is_http_url, parse_date, to_bool, to_int

router = APIRouter(
    prefix="/admin/portfolio", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)
VALID_STATUS = {k for k, _ in PUBLISH_STATUSES}


# --- helpers ----------------------------------------------------------------
def _load_project(db: Session, project_id: int) -> Project:
    project = db.scalar(
        select(Project)
        .where(Project.id == project_id)
        .options(selectinload(Project.images), selectinload(Project.groups), joinedload(Project.category))
    )
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")
    return project


def _images_url(project_id: int) -> str:
    return f"/admin/portfolio/{project_id}/images"


def _redirect_images(project_id: int) -> RedirectResponse:
    return RedirectResponse(_images_url(project_id), status_code=303)


def _category_options(db: Session):
    return flatten(build_tree(db.scalars(select(Category)).all()))


def _next_image_order(project: Project) -> int:
    return max([i.sort_order for i in project.images] or [-1]) + 1


def _ensure_cover(project: Project) -> None:
    images = sorted(project.images, key=lambda i: (i.sort_order, i.id))
    if images and not any(i.is_cover for i in images):
        images[0].is_cover = True


def _valid_group_id(project: Project, raw) -> Optional[int]:
    gid = to_int(raw)
    return gid if gid in {g.id for g in project.groups} else None


def _parse_form(form) -> dict:
    status = form.get("status")
    return {
        "title": clean(form.get("title"), 160),
        "slug": clean(form.get("slug"), 90),
        "summary": clean(form.get("summary"), 320),
        "description": clean(form.get("description"), 10000, multiline=True),
        "client_name": clean(form.get("client_name"), 120),
        "project_url": clean(form.get("project_url"), 300),
        "completed_on": clean(form.get("completed_on"), 10),
        "tags": clean(form.get("tags"), 200),
        "category_id": to_int(form.get("category_id")),
        "status": status if status in VALID_STATUS else "draft",
        "is_featured": to_bool(form.get("is_featured")),
        "seo_title": clean(form.get("seo_title"), 120),
        "seo_description": clean(form.get("seo_description"), 320),
    }


def _validate(db: Session, data: dict) -> List[str]:
    errors = []
    if not data["title"]:
        errors.append("A project title is required.")
    if data["project_url"] and not is_http_url(data["project_url"]):
        errors.append("The project link must start with http:// or https://")
    if data["completed_on"] and parse_date(data["completed_on"]) is None:
        errors.append("The completion date is not valid.")
    if data["category_id"] and db.get(Category, data["category_id"]) is None:
        errors.append("The selected category no longer exists.")
    return errors


def _apply(db: Session, project: Project, data: dict) -> None:
    for key in ("title", "summary", "description", "client_name", "project_url", "tags",
                "status", "is_featured", "seo_title", "seo_description"):
        setattr(project, key, data[key])
    project.category_id = data["category_id"] or None
    project.completed_on = parse_date(data["completed_on"]) if data["completed_on"] else None
    project.slug = unique_slug(db, Project, data["slug"] or data["title"], project.id)
    if project.status == "published" and project.published_at is None:
        project.published_at = utcnow()


# --- list -------------------------------------------------------------------
@router.get("")
def project_list(
    request: Request, q: str = "", status: str = "", category: str = "",
    db: Session = Depends(get_db),
):
    stmt = select(Project).options(selectinload(Project.images), joinedload(Project.category))
    if q.strip():
        stmt = stmt.where(Project.title.ilike(f"%{q.strip()[:80]}%"))
    if status in VALID_STATUS:
        stmt = stmt.where(Project.status == status)
    category_id = to_int(category)
    if category_id:
        stmt = stmt.where(Project.category_id == category_id)
    projects = db.scalars(stmt.order_by(Project.sort_order, Project.id.desc())).all()
    return render(
        request, "admin/projects.html", db, projects=projects, q=q, status=status,
        category=category_id, categories=_category_options(db), statuses=PUBLISH_STATUSES,
    )


@router.post("/reorder")
def project_reorder(
    payload: OrderIn, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    apply_order(db, Project, payload.ids)
    log_activity(db, admin, "reorder", "project", "Reordered portfolio projects", request=request)
    db.commit()
    return JSONResponse({"ok": True})


# --- create / edit ----------------------------------------------------------
@router.get("/new")
def project_new(request: Request, db: Session = Depends(get_db)):
    return render(
        request, "admin/project_form.html", db, project=None, form={}, errors=[],
        categories=_category_options(db), statuses=PUBLISH_STATUSES,
    )


@router.post("/new")
async def project_create(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    data = _parse_form(await request.form())
    errors = _validate(db, data)
    if errors:
        return render(
            request, "admin/project_form.html", db, status_code=400, project=None, form=data,
            errors=errors, categories=_category_options(db), statuses=PUBLISH_STATUSES,
        )
    project = Project()
    _apply(db, project, data)
    db.add(project)
    db.flush()
    log_activity(db, admin, "create", "project", f"Created project '{project.title}'", project.id, request)
    db.commit()
    flash(request, "Project created. Now add its images.")
    return _redirect_images(project.id)


@router.get("/{project_id}/edit")
def project_edit(project_id: int, request: Request, db: Session = Depends(get_db)):
    project = _load_project(db, project_id)
    return render(
        request, "admin/project_form.html", db, project=project, form={}, errors=[],
        categories=_category_options(db), statuses=PUBLISH_STATUSES,
    )


@router.post("/{project_id}/edit")
async def project_update(
    project_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = _load_project(db, project_id)
    data = _parse_form(await request.form())
    errors = _validate(db, data)
    if errors:
        return render(
            request, "admin/project_form.html", db, status_code=400, project=project, form=data,
            errors=errors, categories=_category_options(db), statuses=PUBLISH_STATUSES,
        )
    was_published = project.is_published
    _apply(db, project, data)
    action = "publish" if (project.is_published and not was_published) else "update"
    log_activity(db, admin, action, "project", f"Saved project '{project.title}' ({project.status})", project.id, request)
    db.commit()
    flash(request, "Project saved.")
    return RedirectResponse(f"/admin/portfolio/{project.id}/edit", status_code=303)


@router.post("/{project_id}/status")
async def project_status(
    project_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = get_or_404(db, Project, project_id)
    form = await request.form()
    new_status = form.get("status")
    if new_status not in VALID_STATUS:
        new_status = "draft" if project.is_published else "published"
    project.status = new_status
    if new_status == "published" and project.published_at is None:
        project.published_at = utcnow()
    log_activity(db, admin, "publish" if new_status == "published" else "unpublish", "project",
                 f"Set '{project.title}' to {new_status}", project.id, request)
    db.commit()
    flash(request, f"'{project.title}' is now {new_status}.")
    return RedirectResponse(safe_next(str(form.get("next") or ""), "/admin/portfolio"), status_code=303)


@router.post("/{project_id}/delete")
def project_delete(
    project_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = get_or_404(db, Project, project_id)
    title = project.title
    log_activity(db, admin, "delete", "project", f"Deleted project '{title}'", project.id, request)
    db.delete(project)  # image links go with it; files stay in the media library
    db.commit()
    flash(request, f"Project '{title}' deleted. Its images remain in the media library.")
    return RedirectResponse("/admin/portfolio", status_code=303)


# --- image manager ----------------------------------------------------------
@router.get("/{project_id}/images")
def images_page(project_id: int, request: Request, db: Session = Depends(get_db)):
    project = _load_project(db, project_id)
    zones = [{"group": None, "images": [i for i in project.images if i.group_id is None]}]
    zones += [
        {"group": g, "images": [i for i in project.images if i.group_id == g.id]}
        for g in project.groups
    ]
    library = db.scalars(select(Media).order_by(Media.id.desc()).limit(60)).all()
    return render(
        request, "admin/project_images.html", db, project=project, zones=zones, library=library,
        max_mb=config.MAX_UPLOAD_MB,
    )


@router.post("/{project_id}/images/upload")
async def images_upload(
    project_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = _load_project(db, project_id)
    form = await request.form()
    group_id = _valid_group_id(project, form.get("group_id"))
    files = [f for f in form.getlist("files") if isinstance(f, UploadFile) and f.filename]
    if not files:
        flash(request, "Choose at least one image to upload.", "error")
        return _redirect_images(project_id)

    added, problems = 0, []
    order = _next_image_order(project)
    for upload in files[: config.MAX_FILES_PER_UPLOAD]:
        data = await upload.read(config.MAX_UPLOAD_BYTES + 1)
        try:
            media = store_media(db, data, upload.filename, admin)
        except UploadError as exc:
            problems.append(f"{upload.filename}: {exc}")
            continue
        image = ProjectImage(
            project_id=project.id, group_id=group_id, media_id=media.id, sort_order=order
        )
        db.add(image)
        project.images.append(image)
        order += 1
        added += 1
    if len(files) > config.MAX_FILES_PER_UPLOAD:
        problems.append(f"Only the first {config.MAX_FILES_PER_UPLOAD} files were processed.")
    db.flush()
    _ensure_cover(project)
    if added:
        log_activity(db, admin, "upload", "project", f"Added {added} image(s) to '{project.title}'", project.id, request)
    db.commit()
    if added:
        flash(request, f"{added} image(s) uploaded.")
    for problem in problems:
        flash(request, problem, "error")
    return _redirect_images(project_id)


@router.post("/{project_id}/images/attach")
async def images_attach(
    project_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    """Add images that already exist in the media library."""
    project = _load_project(db, project_id)
    form = await request.form()
    group_id = _valid_group_id(project, form.get("group_id"))
    ids = [i for i in (to_int(v) for v in form.getlist("media_ids")) if i][:100]
    media_items = db.scalars(select(Media).where(Media.id.in_(ids))).all() if ids else []
    if not media_items:
        flash(request, "Select at least one image from the library.", "error")
        return _redirect_images(project_id)
    order = _next_image_order(project)
    for media in media_items:
        image = ProjectImage(project_id=project.id, group_id=group_id, media_id=media.id, sort_order=order)
        db.add(image)
        project.images.append(image)
        order += 1
    db.flush()
    _ensure_cover(project)
    log_activity(db, admin, "attach", "project", f"Attached {len(media_items)} library image(s) to '{project.title}'", project.id, request)
    db.commit()
    flash(request, f"{len(media_items)} image(s) added from the library.")
    return _redirect_images(project_id)


def _get_image(db: Session, project_id: int, image_id: int) -> ProjectImage:
    image = db.get(ProjectImage, image_id)
    if image is None or image.project_id != project_id:
        raise HTTPException(status_code=404, detail="Image not found")
    return image


@router.post("/{project_id}/images/{image_id}/update")
async def image_update(
    project_id: int, image_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    image = _get_image(db, project_id, image_id)
    form = await request.form()
    image.caption = clean(form.get("caption"), 200)
    db.commit()
    flash(request, "Caption saved.")
    return _redirect_images(project_id)


@router.post("/{project_id}/images/{image_id}/cover")
def image_cover(
    project_id: int, image_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = _load_project(db, project_id)
    target = _get_image(db, project_id, image_id)
    for image in project.images:
        image.is_cover = image.id == target.id
    log_activity(db, admin, "update", "project", f"Changed cover image of '{project.title}'", project.id, request)
    db.commit()
    flash(request, "Cover image updated.")
    return _redirect_images(project_id)


@router.post("/{project_id}/images/{image_id}/delete")
def image_delete(
    project_id: int, image_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = _load_project(db, project_id)
    image = _get_image(db, project_id, image_id)
    project.images.remove(image)  # delete-orphan removes the link; the file stays in the library
    db.flush()
    _ensure_cover(project)
    log_activity(db, admin, "update", "project", f"Removed an image from '{project.title}'", project.id, request)
    db.commit()
    flash(request, "Image removed from the project (it is still in the media library).")
    return _redirect_images(project_id)


class Zone(BaseModel):
    group_id: Optional[int] = None
    image_ids: List[int]


class Arrangement(BaseModel):
    zones: List[Zone]


@router.post("/{project_id}/images/arrange")
def images_arrange(
    project_id: int, payload: Arrangement, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    """Save drag-and-drop ordering and moves between groups in one request."""
    project = _load_project(db, project_id)
    by_id = {i.id: i for i in project.images}
    valid_groups = {g.id for g in project.groups}
    position = 0
    for zone in payload.zones:
        gid = zone.group_id if zone.group_id in valid_groups else None
        for image_id in zone.image_ids:
            image = by_id.get(image_id)
            if image is None:
                continue
            image.group_id = gid
            image.sort_order = position
            position += 1
    log_activity(db, admin, "reorder", "project", f"Rearranged images of '{project.title}'", project.id, request)
    db.commit()
    return JSONResponse({"ok": True})


# --- image groups -----------------------------------------------------------
@router.post("/{project_id}/groups/new")
async def group_new(
    project_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = _load_project(db, project_id)
    form = await request.form()
    name = clean(form.get("name"), 120)
    if not name:
        flash(request, "Give the group a name.", "error")
        return _redirect_images(project_id)
    order = max([g.sort_order for g in project.groups] or [-1]) + 1
    db.add(ImageGroup(project_id=project.id, name=name, description=clean(form.get("description"), 300), sort_order=order))
    log_activity(db, admin, "create", "project", f"Added image group '{name}' to '{project.title}'", project.id, request)
    db.commit()
    flash(request, f"Group '{name}' created.")
    return _redirect_images(project_id)


def _get_group(db: Session, project_id: int, group_id: int) -> ImageGroup:
    group = db.get(ImageGroup, group_id)
    if group is None or group.project_id != project_id:
        raise HTTPException(status_code=404, detail="Group not found")
    return group


@router.post("/{project_id}/groups/{group_id}/update")
async def group_update(
    project_id: int, group_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    group = _get_group(db, project_id, group_id)
    form = await request.form()
    name = clean(form.get("name"), 120)
    if not name:
        flash(request, "A group needs a name.", "error")
        return _redirect_images(project_id)
    group.name = name
    group.description = clean(form.get("description"), 300)
    db.commit()
    flash(request, "Group saved.")
    return _redirect_images(project_id)


@router.post("/{project_id}/groups/{group_id}/delete")
def group_delete(
    project_id: int, group_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    group = _get_group(db, project_id, group_id)
    for image in list(group.images):
        image.group_id = None  # images are kept and become ungrouped
    db.flush()
    log_activity(db, admin, "delete", "project", f"Deleted image group '{group.name}'", project_id, request)
    db.delete(group)
    db.commit()
    flash(request, "Group deleted. Its images are now ungrouped.")
    return _redirect_images(project_id)


@router.post("/{project_id}/groups/{group_id}/move")
async def group_move(
    project_id: int, group_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    project = _load_project(db, project_id)
    form = await request.form()
    groups = sorted(project.groups, key=lambda g: (g.sort_order, g.id))
    index = next((i for i, g in enumerate(groups) if g.id == group_id), None)
    if index is not None:
        swap = index - 1 if form.get("direction") == "up" else index + 1
        if 0 <= swap < len(groups):
            groups[index], groups[swap] = groups[swap], groups[index]
        for position, group in enumerate(groups):
            group.sort_order = position
        db.commit()
    return _redirect_images(project_id)
