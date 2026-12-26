"""Child profile photo: square, small, and only ever served to the child's guardians and school staff."""

from io import BytesIO

from django.core.files.base import ContentFile
from django.http import FileResponse
from PIL import Image, ImageOps
from rest_framework.exceptions import NotFound, ValidationError

SIDE = 512  # enough for a profile circle, small on mobile data
MAX_UPLOAD = 10 * 1024 * 1024


def save_child_photo(child, uploaded) -> None:
    """Crop to a square, re-encode as JPEG (this also drops location data in the photo), replace the old one."""
    if uploaded is None:
        raise ValidationError({"image": "Choose a photo."})
    if uploaded.size > MAX_UPLOAD:
        raise ValidationError({"image": "The photo is too big (max 10 MB)."})
    try:
        img = Image.open(uploaded)
        img = ImageOps.exif_transpose(img)
        img.load()
    except (OSError, ValueError, Image.DecompressionBombError):
        raise ValidationError({"image": "Upload a valid JPEG or PNG image."}) from None
    img = ImageOps.fit(img.convert("RGB"), (SIDE, SIDE))
    buf = BytesIO()
    img.save(buf, "JPEG", quality=82, optimize=True)
    old = child.photo.name if child.photo else None
    child.photo.save("photo.jpg", ContentFile(buf.getvalue()), save=False)
    child.save(update_fields=["photo", "updated_at"])
    if old:
        child.photo.storage.delete(old)


def delete_child_photo(child) -> None:
    if child.photo:
        name = child.photo.name
        child.photo = ""
        child.save(update_fields=["photo", "updated_at"])
        child.photo.storage.delete(name)


def photo_response(child):
    if not child.photo:
        raise NotFound("No photo.")
    response = FileResponse(child.photo.open("rb"), content_type="image/jpeg")
    response["Cache-Control"] = "private, max-age=86400"
    return response
