"""Image upload validation, processing and storage."""
import io
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict

from PIL import Image, ImageOps, UnidentifiedImageError

from . import config, storage

ALLOWED_EXTENSIONS = {
    ".jpg": {"JPEG"},
    ".jpeg": {"JPEG"},
    ".png": {"PNG"},
    ".webp": {"WEBP"},
}
FORMAT_EXT = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp"}
FORMAT_MIME = {"JPEG": "image/jpeg", "PNG": "image/png", "WEBP": "image/webp"}
MAX_DIMENSION = 2400
THUMB_DIMENSION = 480
MAX_PIXELS = 50_000_000


class UploadError(ValueError):
    """Raised with a message safe to show to the administrator."""


def _encode(img: Image.Image, fmt: str) -> bytes:
    output = io.BytesIO()

    if fmt == "JPEG":
        img.save(output, "JPEG", quality=85, optimize=True, progressive=True)
    elif fmt == "PNG":
        img.save(output, "PNG", optimize=True)
    else:
        img.save(output, "WEBP", quality=85, method=4)

    return output.getvalue()


def process_and_store(data: bytes, original_name: str) -> Dict:
    """Validate, re-encode and store an image and its thumbnail."""
    if not data:
        raise UploadError("The file is empty.")

    if len(data) > config.MAX_UPLOAD_BYTES:
        raise UploadError(f"The file is larger than {config.MAX_UPLOAD_MB} MB.")

    extension = Path(original_name or "").suffix.lower()

    if extension not in ALLOWED_EXTENSIONS:
        raise UploadError("Only JPG, PNG and WebP images are allowed.")

    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.width * probe.height > MAX_PIXELS:
                raise UploadError(
                    "The image has too many pixels (maximum about 50 megapixels)."
                )
            probe.verify()

        image = Image.open(io.BytesIO(data))
        fmt = image.format
        image.load()

    except UploadError:
        raise
    except (
        UnidentifiedImageError,
        OSError,
        SyntaxError,
        ValueError,
        Image.DecompressionBombError,
    ):
        raise UploadError("This file is not a valid image.")

    if fmt not in ALLOWED_EXTENSIONS[extension]:
        raise UploadError("The file content does not match its extension.")

    image = ImageOps.exif_transpose(image)

    if fmt == "JPEG" and image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    elif fmt in ("PNG", "WEBP") and image.mode not in ("RGB", "RGBA", "L", "LA"):
        image = image.convert("RGBA")

    image.thumbnail(
        (MAX_DIMENSION, MAX_DIMENSION),
        Image.Resampling.LANCZOS,
    )

    width, height = image.size

    now = datetime.now(timezone.utc)
    rel_dir = f"{now:%Y}/{now:%m}"
    stem = secrets.token_hex(16)
    ext_out = FORMAT_EXT[fmt]

    rel_path = f"{rel_dir}/{stem}{ext_out}"
    rel_thumb = f"{rel_dir}/{stem}_thumb{ext_out}"

    original_bytes = _encode(image, fmt)

    thumb = image.copy()
    thumb.thumbnail(
        (THUMB_DIMENSION, THUMB_DIMENSION),
        Image.Resampling.LANCZOS,
    )
    thumb_bytes = _encode(thumb, fmt)

    uploaded = []

    try:
        storage.upload_object(rel_path, original_bytes, FORMAT_MIME[fmt])
        uploaded.append(rel_path)

        storage.upload_object(rel_thumb, thumb_bytes, FORMAT_MIME[fmt])
        uploaded.append(rel_thumb)

    except Exception:
        if uploaded:
            storage.delete_objects(*uploaded)
        raise

    return {
        "path": rel_path,
        "thumb_path": rel_thumb,
        "mime": FORMAT_MIME[fmt],
        "size_bytes": len(original_bytes),
        "width": width,
        "height": height,
    }


def delete_files(*relative_paths: str) -> None:
    try:
        storage.delete_objects(*relative_paths)
    except (ValueError, OSError):
        return
