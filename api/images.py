"""Image uploads (avatars, playlist covers, official live covers): validation and storage.

Every upload is checked (declared type, file extension, size), verified by Pillow and re-encoded,
which also strips anything embedded in the original file. Files are served from api/static/.
"""
import io
import os
import time
from typing import Optional, Set

from fastapi import HTTPException, UploadFile
from PIL import Image, UnidentifiedImageError

STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
MAX_BYTES = 5 * 1024 * 1024
COVER_MIME = {"image/jpeg", "image/png", "image/webp"}
COVER_EXT = {".jpg", ".jpeg", ".png", ".webp"}


def static_dir(name: str) -> str:
    path = os.path.join(STATIC_DIR, name)
    os.makedirs(path, exist_ok=True)
    return path


async def read_image(file: UploadFile, allowed_mime: Set[str] = COVER_MIME, allowed_ext: Optional[Set[str]] = COVER_EXT,
                     type_error: str = "Only JPEG, PNG, and WEBP images are allowed.") -> Image.Image:
    """The uploaded image as RGB, or HTTP 400 if it isn't an allowed, intact image of at most 5 MB."""
    if file.content_type not in allowed_mime:
        raise HTTPException(status_code=400, detail=type_error)
    if allowed_ext is not None and os.path.splitext(file.filename or "")[-1].lower() not in allowed_ext:
        raise HTTPException(status_code=400, detail=type_error)
    data = await file.read()
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=400, detail="File too large. Maximum size is 5MB.")
    try:
        Image.open(io.BytesIO(data)).verify()   # verify() closes the image: open it again to use it
        return Image.open(io.BytesIO(data)).convert("RGB")
    except (UnidentifiedImageError, Exception):
        raise HTTPException(status_code=400, detail="Invalid or corrupted image file.")


def save_image(img: Image.Image, folder: str, filename: str, max_size: int, fmt: str = "JPEG",
               resample=Image.Resampling.BICUBIC) -> str:
    """Shrink to fit max_size, save under api/static/<folder>/, and return its URL (with a cache-busting ?v=)."""
    img.thumbnail((max_size, max_size), resample)
    img.save(os.path.join(static_dir(folder), filename), fmt, quality=85)
    return f"/api/static/{folder}/{filename}?v={int(time.time())}"


def delete_static_file(url: Optional[str], folder: str):
    """Delete the file behind a URL returned by save_image (nothing for external or missing files)."""
    prefix = f"/api/static/{folder}/"
    if url and prefix in url:
        path = os.path.join(static_dir(folder), url.split(prefix)[-1].split("?")[0])
        if os.path.isfile(path):
            os.remove(path)
