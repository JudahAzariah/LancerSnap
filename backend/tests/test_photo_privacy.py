"""Report photos keep no location or other metadata (LS-31; RC-09).

Pillow builds every test image in memory; no real storage or network is used.
"""

import io
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageCms, PngImagePlugin

from app.photo_privacy import (
    PhotoNotCleanable,
    has_location,
    has_metadata,
    strip_metadata,
)
from tests.conftest import FakeStorage, auth_as, create_location, create_user
from tests.test_analysis import jpeg

Db = psycopg.Connection[Any]


def gps_jpeg(width: int = 64, height: int = 48, orientation: int | None = None) -> bytes:
    image = Image.new("RGB", (width, height), (200, 30, 30))
    exif = Image.Exif()
    exif[0x010F] = "TestCamera"  # Make
    exif[0x0132] = "2026:12:05 10:00:00"  # DateTime
    exif[0x8825] = {1: "N", 2: (34.0, 0.0, 0.0), 3: "W", 4: (117.0, 0.0, 0.0)}
    if orientation is not None:
        exif[0x0112] = orientation
    output = io.BytesIO()
    image.save(output, format="JPEG", exif=exif, comment=b"taken at home")
    return output.getvalue()


# --- The cleaning function ------------------------------------------------------------


def test_gps_and_all_other_exif_are_removed() -> None:
    original = gps_jpeg()
    assert has_location(original) and has_metadata(original)
    clean = strip_metadata(original)
    assert clean.content_type == "image/jpeg"
    assert not has_location(clean.data)
    assert not has_metadata(clean.data)
    with Image.open(io.BytesIO(clean.data)) as image:
        assert image.size == (64, 48)  # The picture itself is kept.
        assert "comment" not in image.info


def test_the_camera_orientation_is_applied_before_the_exif_is_dropped() -> None:
    # Orientation 6 means "rotate 90° clockwise to display": a 64x48 file shows as 48x64.
    clean = strip_metadata(gps_jpeg(64, 48, orientation=6))
    with Image.open(io.BytesIO(clean.data)) as image:
        assert image.size == (48, 64)
        assert 0x0112 not in image.getexif()


def test_png_stays_png_without_text_chunks() -> None:
    info = PngImagePlugin.PngInfo()
    info.add_text("Location", "34.0 N, 117.0 W")
    output = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 255, 128)).save(output, format="PNG", pnginfo=info)
    clean = strip_metadata(output.getvalue())
    assert clean.content_type == "image/png"
    with Image.open(io.BytesIO(clean.data)) as image:
        assert "Location" not in image.info and image.mode == "RGBA"


def test_webp_stays_webp_without_exif() -> None:
    exif = Image.Exif()
    exif[0x8825] = {2: (34.0, 0.0, 0.0)}
    output = io.BytesIO()
    Image.new("RGB", (10, 10)).save(output, format="WEBP", exif=exif)
    assert has_location(output.getvalue())
    clean = strip_metadata(output.getvalue())
    assert clean.content_type == "image/webp" and not has_location(clean.data)


def test_the_colour_profile_is_kept() -> None:
    icc = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
    output = io.BytesIO()
    Image.new("RGB", (10, 10)).save(output, format="JPEG", icc_profile=icc)
    with Image.open(io.BytesIO(strip_metadata(output.getvalue()).data)) as image:
        assert image.info.get("icc_profile") == icc


@pytest.mark.parametrize("data", [b"", b"not an image", b"\x00\x00\x00\x18ftypheic" + b"0" * 64])
def test_photos_that_cannot_be_decoded_are_refused(data: bytes) -> None:
    with pytest.raises(PhotoNotCleanable):
        strip_metadata(data)


# --- Submission ------------------------------------------------------------------------


def _upload(client: TestClient, storage: FakeStorage, student: Any, data: bytes) -> str:
    ticket = client.post(
        "/media/uploads",
        headers=auth_as(student),
        json={"content_type": "image/jpeg", "size_bytes": len(data)},
    ).json()
    storage.put(ticket["object_path"], data=data)
    return ticket["media_id"]


def _submit(client: TestClient, db: Db, student: Any, media_id: str) -> Any:
    return client.post(
        "/reports",
        headers=auth_as(student),
        json={"media_id": media_id, "location_id": str(create_location(db))},
    )


def test_a_submitted_photo_is_stored_without_its_location(
    client: TestClient, db: Db, storage: FakeStorage
) -> None:
    student = create_user(db)
    media_id = _upload(client, storage, student, gps_jpeg())
    assert _submit(client, db, student, media_id).status_code == 201

    (path,) = storage.replaced
    stored = storage.contents[path]
    assert not has_location(stored) and not has_metadata(stored)
    row = db.execute(
        "select size_bytes, content_type from public.report_media where id = %s", (media_id,)
    ).fetchone()
    assert row == {"size_bytes": len(stored), "content_type": "image/jpeg"}


def test_a_photo_that_cannot_be_cleaned_is_refused_and_no_report_is_made(
    client: TestClient, db: Db, storage: FakeStorage
) -> None:
    student = create_user(db)
    media_id = _upload(client, storage, student, b"not really a jpeg")
    response = _submit(client, db, student, media_id)
    assert response.status_code == 422
    assert "could not be processed" in response.json()["detail"]
    assert storage.replaced == []
    assert db.execute("select count(*) as n from public.reports").fetchone()["n"] == 0


def test_if_the_clean_copy_cannot_be_saved_the_report_is_not_submitted(
    client: TestClient, db: Db, storage: FakeStorage
) -> None:
    student = create_user(db)
    media_id = _upload(client, storage, student, gps_jpeg())
    storage.fail_replace = True
    response = _submit(client, db, student, media_id)
    assert response.status_code == 502
    assert db.execute("select count(*) as n from public.reports").fetchone()["n"] == 0
    # The photo is still free to use once storage recovers.
    storage.fail_replace = False
    assert _submit(client, db, student, media_id).status_code == 201


def test_the_ai_analyzes_the_clean_copy(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any
) -> None:
    from app.ai.mock import MockProvider
    from tests.test_analysis import run_once

    student = create_user(db)
    media_id = _upload(client, storage, student, jpeg(with_gps=True))
    assert _submit(client, db, student, media_id).status_code == 201
    provider = MockProvider()
    run_once(provider, storage)
    (sent,) = provider.requests
    assert not has_location(sent.image)
