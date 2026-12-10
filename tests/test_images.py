"""api/images.py: upload validation and storage (no database)."""
import asyncio
import io
import os
import shutil

import pytest
from fastapi import HTTPException, UploadFile
from PIL import Image
from starlette.datastructures import Headers

from api import images

FOLDER = "_pytest_images"


def upload(data: bytes, content_type: str, filename: str) -> UploadFile:
    return UploadFile(io.BytesIO(data), filename=filename, headers=Headers({"content-type": content_type}))


def png_bytes(size=(1200, 900)) -> bytes:
    buf = io.BytesIO(); Image.new("RGBA", size, (255, 0, 0, 128)).save(buf, "PNG"); return buf.getvalue()


@pytest.fixture(autouse=True)
def cleanup():
    yield
    shutil.rmtree(os.path.join(images.STATIC_DIR, FOLDER), ignore_errors=True)


def test_valid_image_is_resized_saved_and_deleted():
    img = asyncio.run(images.read_image(upload(png_bytes(), "image/png", "cover.png")))
    assert img.mode == "RGB"
    url = images.save_image(img, FOLDER, "x.jpg", 600)
    path = os.path.join(images.STATIC_DIR, FOLDER, "x.jpg")
    assert url.startswith(f"/api/static/{FOLDER}/x.jpg?v=") and os.path.isfile(path)
    assert max(Image.open(path).size) == 600
    images.delete_static_file(url, FOLDER)
    assert not os.path.exists(path)
    images.delete_static_file("https://example.com/other.jpg", FOLDER)   # external URL: nothing to do


@pytest.mark.parametrize("data,ctype,name,detail", [
    (png_bytes(), "image/gif", "a.png", "Only JPEG, PNG, and WEBP"),          # declared type
    (png_bytes(), "image/png", "a.exe", "Only JPEG, PNG, and WEBP"),          # extension
    (b"x" * (images.MAX_BYTES + 1), "image/png", "a.png", "too large"),       # size
    (b"not an image at all", "image/png", "a.png", "Invalid or corrupted"),   # content
])
def test_bad_uploads_are_rejected(data, ctype, name, detail):
    with pytest.raises(HTTPException) as e:
        asyncio.run(images.read_image(upload(data, ctype, name)))
    assert e.value.status_code == 400 and detail in e.value.detail


def test_avatar_rules():
    # Avatars: JPEG or PNG only, any filename.
    asyncio.run(images.read_image(upload(png_bytes(), "image/png", "blob"), allowed_mime={"image/jpeg", "image/png"},
                                  allowed_ext=None))
    with pytest.raises(HTTPException):
        asyncio.run(images.read_image(upload(png_bytes(), "image/webp", "a.webp"), allowed_mime={"image/jpeg", "image/png"},
                                      allowed_ext=None, type_error="Only JPEG or PNG images are allowed."))
