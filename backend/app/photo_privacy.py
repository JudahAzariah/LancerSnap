"""Remove location and other metadata from report photos (LS-31; RC-09, privacy).

A camera photo can carry where it was taken (GPS), when, and on which device.
LancerSnap needs none of that: the location comes only from the campus place
the student picks. Every report photo is re-encoded from its pixels before a
report is accepted, and the clean copy replaces the uploaded file, so the
stored photo keeps no EXIF (including GPS), XMP, or comment data.

The picture itself is kept: the camera's orientation is applied first, the
resolution is unchanged, and the colour profile (ICC) is kept because it
identifies no one. A photo that cannot be decoded here (for example HEIC,
which the app converts to JPEG before upload) is refused instead of being
stored with its metadata.
"""

import io
from dataclasses import dataclass

from PIL import Image, ImageOps, UnidentifiedImageError

from app.storage import MAX_UPLOAD_BYTES

JPEG_QUALITY = 90
# Formats re-encoded as themselves; anything else (for example MPO, a JPEG
# with extra frames) becomes a single-frame JPEG.
_KEEP_FORMAT = {"PNG": ("PNG", "image/png"), "WEBP": ("WEBP", "image/webp")}
# EXIF IFD tag for the GPS block.
GPS_IFD = 0x8825


class PhotoNotCleanable(Exception):
    """The photo could not be decoded or re-encoded, so it cannot be stored safely."""


@dataclass(frozen=True)
class CleanPhoto:
    data: bytes
    content_type: str


def has_location(data: bytes) -> bool:
    """True if the image carries a GPS position (used by checks and tests)."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            gps = image.getexif().get_ifd(GPS_IFD)
    except (UnidentifiedImageError, OSError, ValueError):
        return False
    return bool(gps)


def has_metadata(data: bytes) -> bool:
    """True if any EXIF, XMP, or comment data is present."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            info = image.info
            return bool(image.getexif()) or any(
                key in info for key in ("exif", "xmp", "XML:com.adobe.xmp", "comment")
            )
    except (UnidentifiedImageError, OSError, ValueError):
        return False


def strip_metadata(data: bytes) -> CleanPhoto:
    """Re-encode `data` without metadata. Raises PhotoNotCleanable if that is not possible."""
    try:
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            source_format = (image.format or "").upper()
            icc = image.info.get("icc_profile")
            # Respect the camera's orientation flag before the EXIF is dropped.
            picture = ImageOps.exif_transpose(image).copy()
        # Pillow reuses `info` (EXIF, comment, XMP, ...) when saving unless it is
        # cleared, so drop all of it; only the colour profile is passed back below.
        picture.info = {}
        if hasattr(picture, "_exif"):
            picture._exif = None
    except (UnidentifiedImageError, OSError, ValueError, Image.DecompressionBombError) as error:
        raise PhotoNotCleanable("unreadable") from error

    target_format, content_type = _KEEP_FORMAT.get(source_format, ("JPEG", "image/jpeg"))
    output = io.BytesIO()
    extra: dict[str, object] = {"icc_profile": icc} if icc else {}
    try:
        if target_format == "JPEG":
            if picture.mode not in ("RGB", "L"):
                picture = picture.convert("RGB")
            # No exif= argument, so no EXIF (or GPS) is written.
            picture.save(output, format="JPEG", quality=JPEG_QUALITY, optimize=True, **extra)
        elif target_format == "PNG":
            # No pnginfo= argument, so no text chunks are written.
            picture.save(output, format="PNG", optimize=True, **extra)
        else:
            picture.save(output, format="WEBP", quality=JPEG_QUALITY, **extra)
    except (OSError, ValueError) as error:
        raise PhotoNotCleanable("unwritable") from error

    cleaned = output.getvalue()
    # Check the result rather than trust the encoder.
    if has_metadata(cleaned) or len(cleaned) > MAX_UPLOAD_BYTES:
        raise PhotoNotCleanable("not clean")
    return CleanPhoto(data=cleaned, content_type=content_type)
