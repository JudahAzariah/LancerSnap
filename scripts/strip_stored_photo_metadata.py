"""One-time cleanup (LS-31): remove metadata from report photos already in storage.

Photos stored before LS-31 may still carry the camera's GPS position, date,
and device. This re-encodes each stored report photo with the same function
the backend now uses at submission, replaces the stored file, checks that no
metadata remains, and updates the recorded size and type.

    backend/.venv/Scripts/python.exe scripts/strip_stored_photo_metadata.py          # dry run
    backend/.venv/Scripts/python.exe scripts/strip_stored_photo_metadata.py --apply  # overwrite

The dry run changes nothing. `--apply` overwrites objects in the storage
bucket and cannot be undone (the picture is kept; only metadata is dropped).
It never prints locations or other metadata values, only yes/no.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

import psycopg
from app.config import Settings
from app.photo_privacy import (
    PhotoNotCleanable,
    has_location,
    has_metadata,
    strip_metadata,
)
from app.storage import StorageError, storage_from_settings
from psycopg.rows import dict_row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument(
        "--apply", action="store_true", help="overwrite the stored photos"
    )
    args = parser.parse_args(argv)

    settings = Settings()
    storage = storage_from_settings(settings)
    if storage is None or not settings.database_url:
        print("Database or photo storage is not configured in backend/.env.")
        return 1

    with psycopg.connect(
        settings.database_url, row_factory=dict_row, prepare_threshold=None
    ) as db:
        rows = db.execute(
            """
            select m.id, m.object_path, r.reference_code
            from public.report_media m
            left join public.reports r on r.id = m.report_id
            order by r.reference_code nulls last, m.created_at
            """
        ).fetchall()
        needs, cleaned, failed = 0, 0, 0
        for row in rows:
            label = row["reference_code"] or "(upload never submitted)"
            try:
                data = storage.download(row["object_path"])
            except StorageError as error:
                print(f"{label}: could not download ({error}); skipped")
                failed += 1
                continue
            gps, meta = has_location(data), has_metadata(data)
            if not meta:
                print(f"{label}: already clean")
                continue
            needs += 1
            if not args.apply:
                print(
                    f"{label}: has metadata (GPS: {'yes' if gps else 'no'}) - would clean"
                )
                continue
            try:
                clean = strip_metadata(data)
                storage.replace(row["object_path"], clean.data, clean.content_type)
                stored = storage.download(row["object_path"])
            except (PhotoNotCleanable, StorageError) as error:
                print(f"{label}: NOT cleaned ({type(error).__name__}: {error})")
                failed += 1
                continue
            if has_metadata(stored) or has_location(stored):
                print(f"{label}: verification FAILED, metadata still present")
                failed += 1
                continue
            with db.transaction():
                db.execute(
                    "update public.report_media set size_bytes = %s, content_type = %s"
                    " where id = %s",
                    (len(stored), clean.content_type, row["id"]),
                )
            cleaned += 1
            print(
                f"{label}: cleaned and verified ({len(data) // 1024} KB -> {len(stored) // 1024} KB)"
            )

    mode = "applied" if args.apply else "dry run"
    print(
        f"\n{mode}: {len(rows)} photos, {needs} with metadata, {cleaned} cleaned, {failed} failed"
    )
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
