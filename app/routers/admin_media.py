"""Local media library."""
from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from starlette.datastructures import UploadFile

from .. import config
from ..activity import log_activity
from ..crud_helpers import get_or_404
from ..database import get_db
from ..deps import csrf_protect, flash, require_admin
from ..media_service import store_media
from ..media_utils import UploadError, delete_files
from ..models import AdminUser, Media, ProjectImage
from ..templating import render
from ..utils import clean, to_int

router = APIRouter(
    prefix="/admin/media", dependencies=[Depends(require_admin), Depends(csrf_protect)]
)
PAGE_SIZE = 24


@router.get("")
def media_library(request: Request, q: str = "", page: int = 1, db: Session = Depends(get_db)):
    stmt = select(Media)
    count_stmt = select(func.count()).select_from(Media)
    if q.strip():
        like = f"%{q.strip()[:80]}%"
        stmt = stmt.where(Media.original_name.ilike(like) | Media.alt_text.ilike(like))
        count_stmt = count_stmt.where(Media.original_name.ilike(like) | Media.alt_text.ilike(like))
    total = db.scalar(count_stmt) or 0
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    page = min(max(1, page), pages)
    items = db.scalars(
        stmt.order_by(Media.id.desc()).offset((page - 1) * PAGE_SIZE).limit(PAGE_SIZE)
    ).all()
    usage = {}
    if items:
        usage = dict(
            db.execute(
                select(ProjectImage.media_id, func.count())
                .where(ProjectImage.media_id.in_([m.id for m in items]))
                .group_by(ProjectImage.media_id)
            ).all()
        )
    return render(
        request, "admin/media.html", db, items=items, usage=usage, q=q, page=page, pages=pages,
        total=total, max_mb=config.MAX_UPLOAD_MB,
    )


@router.post("/upload")
async def media_upload(
    request: Request, db: Session = Depends(get_db), admin: AdminUser = Depends(require_admin)
):
    form = await request.form()
    files = [f for f in form.getlist("files") if isinstance(f, UploadFile) and f.filename]
    if not files:
        flash(request, "Choose at least one image to upload.", "error")
        return RedirectResponse("/admin/media", status_code=303)
    added, problems = 0, []
    for upload in files[: config.MAX_FILES_PER_UPLOAD]:
        data = await upload.read(config.MAX_UPLOAD_BYTES + 1)
        try:
            store_media(db, data, upload.filename, admin)
            added += 1
        except UploadError as exc:
            problems.append(f"{upload.filename}: {exc}")
    if len(files) > config.MAX_FILES_PER_UPLOAD:
        problems.append(f"Only the first {config.MAX_FILES_PER_UPLOAD} files were processed.")
    if added:
        log_activity(db, admin, "upload", "media", f"Uploaded {added} image(s) to the media library", request=request)
    db.commit()
    if added:
        flash(request, f"{added} image(s) uploaded.")
    for problem in problems:
        flash(request, problem, "error")
    return RedirectResponse("/admin/media", status_code=303)


@router.post("/{media_id}/update")
async def media_update(
    media_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    media = get_or_404(db, Media, media_id)
    form = await request.form()
    media.alt_text = clean(form.get("alt_text"), 200)
    db.commit()
    flash(request, "Description saved.")
    return RedirectResponse("/admin/media", status_code=303)


@router.post("/{media_id}/delete")
def media_delete(
    media_id: int, request: Request, db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_admin),
):
    media = get_or_404(db, Media, media_id)
    in_use = db.scalar(select(func.count()).select_from(ProjectImage).where(ProjectImage.media_id == media.id))
    if in_use:
        flash(request, f"This image is used in {in_use} project slot(s). Remove it from those projects first.", "error")
        return RedirectResponse("/admin/media", status_code=303)
    path, thumb = media.path, media.thumb_path
    log_activity(db, admin, "delete", "media", f"Deleted media file '{media.original_name}'", media.id, request)
    db.delete(media)
    db.commit()
    delete_files(path, thumb)
    flash(request, "Image deleted.")
    return RedirectResponse("/admin/media", status_code=303)
