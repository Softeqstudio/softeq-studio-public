"""Local and Supabase Storage backends."""
from functools import lru_cache
from pathlib import Path, PurePosixPath
from urllib.parse import quote

from . import config


def _safe_key(key: str) -> str:
    """Reject unsafe storage object keys."""
    if not isinstance(key, str) or not key:
        raise ValueError("Invalid storage object key.")

    normalized = key.replace("\\", "/")
    path = PurePosixPath(normalized)

    if path.is_absolute() or ".." in path.parts or "." in path.parts:
        raise ValueError("Invalid storage object key.")

    return normalized


@lru_cache(maxsize=1)
def _supabase_client():
    from supabase import create_client

    return create_client(config.SUPABASE_URL, config.SUPABASE_SECRET_KEY)


def upload_object(key: str, data: bytes, content_type: str) -> None:
    key = _safe_key(key)

    if config.STORAGE_BACKEND == "local":
        root = config.UPLOAD_DIR.resolve()
        target = (root / key).resolve()

        if root not in target.parents:
            raise ValueError("Storage path escapes upload directory.")

        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return

    _supabase_client().storage.from_(config.SUPABASE_BUCKET).upload(
        key,
        data,
        file_options={
            "content-type": content_type,
            "upsert": "false",
        },
    )


def delete_objects(*keys: str) -> None:
    safe_keys = [_safe_key(key) for key in keys if key]
    if not safe_keys:
        return

    if config.STORAGE_BACKEND == "local":
        root = config.UPLOAD_DIR.resolve()

        for key in safe_keys:
            target = (root / key).resolve()
            if root in target.parents:
                target.unlink(missing_ok=True)
        return

    _supabase_client().storage.from_(config.SUPABASE_BUCKET).remove(safe_keys)


def public_url(key: str) -> str:
    key = _safe_key(key)

    if config.STORAGE_BACKEND == "local":
        return "/media/" + quote(key, safe="/")

    return _supabase_client().storage.from_(
        config.SUPABASE_BUCKET
    ).get_public_url(key)
