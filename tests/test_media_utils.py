import io

import pytest
from PIL import Image

from app import config
from app.media_utils import UploadError, delete_files, process_and_store


def _image_bytes(fmt="PNG", size=(1200, 800), color=(30, 120, 200)):
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, fmt)
    return buf.getvalue()


def test_valid_image_is_stored_with_thumbnail():
    info = process_and_store(_image_bytes("PNG"), "Photo.PNG")
    assert info["mime"] == "image/png"
    assert (config.UPLOAD_DIR / info["path"]).is_file()
    assert (config.UPLOAD_DIR / info["thumb_path"]).is_file()
    with Image.open(config.UPLOAD_DIR / info["thumb_path"]) as thumb:
        assert max(thumb.size) <= 480
    assert info["path"].endswith(".png") and "Photo" not in info["path"]  # random server-side name


def test_large_images_are_downscaled():
    info = process_and_store(_image_bytes("JPEG", (5000, 3000)), "big.jpg")
    assert max(info["width"], info["height"]) <= 2400


def test_rejects_disallowed_extension():
    with pytest.raises(UploadError):
        process_and_store(_image_bytes(), "shell.php")
    with pytest.raises(UploadError):
        process_and_store(b"<svg onload=alert(1)>", "x.svg")


def test_rejects_fake_image_with_image_extension():
    with pytest.raises(UploadError):
        process_and_store(b"<?php echo 1; ?>", "evil.jpg")


def test_rejects_extension_content_mismatch():
    with pytest.raises(UploadError):
        process_and_store(_image_bytes("PNG"), "actually-png.jpg")


def test_rejects_empty_and_oversize(monkeypatch):
    with pytest.raises(UploadError):
        process_and_store(b"", "a.png")
    monkeypatch.setattr(config, "MAX_UPLOAD_BYTES", 100)
    with pytest.raises(UploadError):
        process_and_store(_image_bytes(), "a.png")


def test_delete_files_stays_inside_upload_dir(tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("keep me")
    delete_files("../" * 10 + str(outside).lstrip("/"))
    assert outside.exists()
    info = process_and_store(_image_bytes(), "a.png")
    delete_files(info["path"], info["thumb_path"])
    assert not (config.UPLOAD_DIR / info["path"]).exists()
