"""Glue between validated image processing and the Media table."""
from typing import Optional

from sqlalchemy.orm import Session

from .media_utils import process_and_store
from .models import AdminUser, Media


def store_media(
    db: Session, data: bytes, filename: str, admin: Optional[AdminUser], alt_text: str = ""
) -> Media:
    """Validate and store an image, add its Media row and flush. Raises UploadError."""
    info = process_and_store(data, filename)
    media = Media(
        original_name=(filename or "")[:255],
        alt_text=alt_text[:200],
        uploaded_by=admin.id if admin else None,
        **info,
    )
    db.add(media)
    db.flush()
    return media
