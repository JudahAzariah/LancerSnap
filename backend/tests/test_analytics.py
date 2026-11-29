"""Administrator report analytics (LS-23; US-12, RC-01)."""

from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from tests.conftest import auth_as, create_location, create_user
from tests.test_analysis_schema import add_category

Db = psycopg.Connection[Any]

T0 = datetime(2026, 11, 2, 9, 0, tzinfo=UTC)  # a Monday


def add_report(
    db: Db,
    *,
    location: UUID,
    category: UUID | None,
    submitted: datetime,
    history: list[tuple[str, timedelta]] = (),  # type: ignore[assignment]
) -> UUID:
    """A report submitted at `submitted`, then moved through `history` (status, time after)."""
    student = create_user(db)
    row = db.execute(
        """
        insert into public.reports (submitter_id, location_id, category_id, created_at)
        values (%s, %s, %s, %s) returning id
        """,
        (student, location, category, submitted),
    ).fetchone()
    report = UUID(str(row["id"]))
    db.execute(
        "insert into public.status_history (report_id, from_status, to_status, created_at)"
        " values (%s, null, 'submitted', %s)",
        (report, submitted),
    )
    previous = "submitted"
    for to, after in history:
        db.execute(
            "insert into public.status_history (report_id, from_status, to_status, created_at)"
            " values (%s, %s, %s, %s)",
            (report, previous, to, submitted + after),
        )
        previous = to
    db.execute("update public.reports set status = %s where id = %s", (previous, report))
    return report


@pytest.fixture
def world(db: Db) -> dict[str, Any]:
    library, gym = create_location(db, "Library"), create_location(db, "Gym")
    lighting, plumbing = add_category(db, "Lighting"), add_category(db, "Plumbing")
    h = timedelta(hours=1)
    # 1. Library / Lighting, resolved after 2 h, then closed.
    add_report(
        db,
        location=library,
        category=lighting,
        submitted=T0,
        history=[("assigned", 0.1 * h), ("in_progress", h), ("resolved", 2 * h), ("closed", 5 * h)],
    )
    # 2. Library / Lighting, resolved after 10 h, reopened, resolved again after 40 h.
    add_report(
        db,
        location=library,
        category=lighting,
        submitted=T0 + timedelta(days=1),
        history=[
            ("assigned", 0.1 * h),
            ("in_progress", h),
            ("resolved", 10 * h),
            ("reopened", 20 * h),
            ("in_progress", 30 * h),
            ("resolved", 40 * h),
        ],
    )
    # 3. Gym / Plumbing, resolved after 6 h; submitted the next week.
    add_report(
        db,
        location=gym,
        category=plumbing,
        submitted=T0 + timedelta(days=8),
        history=[("assigned", 0.1 * h), ("in_progress", h), ("resolved", 6 * h)],
    )
    # 4. Gym / no category, still in progress.
    add_report(
        db,
        location=gym,
        category=None,
        submitted=T0 + timedelta(days=9),
        history=[("assigned", 0.1 * h), ("in_progress", h)],
    )
    # 5. Library / Plumbing, just submitted, in a later month.
    add_report(db, location=library, category=plumbing, submitted=T0 + timedelta(days=30))
    return {
        "library": library,
        "gym": gym,
        "lighting": lighting,
        "plumbing": plumbing,
        "admin": create_user(db, "administrator"),
        "staff": create_user(db, "staff"),
        "student": create_user(db),
    }


def analytics(client: TestClient, w: dict[str, Any], **params: Any) -> dict[str, Any]:
    response = client.get("/admin/analytics", headers=auth_as(w["admin"]), params=params)
    assert response.status_code == 200, response.text
    return response.json()


def counts(items: list[dict[str, Any]]) -> dict[str, int]:
    return {item["label"]: item["count"] for item in items}


def test_counts_by_status_category_and_location(client: TestClient, world: dict[str, Any]) -> None:
    body = analytics(client, world)
    assert body["total"] == 5
    # Every status is listed, in workflow order, even with zero reports.
    assert [(s["key"], s["count"]) for s in body["by_status"]] == [
        ("submitted", 1),
        ("assigned", 0),
        ("in_progress", 1),
        ("resolved", 2),
        ("reopened", 0),
        ("closed", 1),
    ]
    assert counts(body["by_category"]) == {"Lighting": 2, "Plumbing": 2, "No category yet": 1}
    assert [c["key"] for c in body["by_category"] if c["label"] == "No category yet"] == [None]
    assert counts(body["by_location"]) == {"Library": 3, "Gym": 2}
    assert body["by_location"][0]["label"] == "Library"  # most reports first


def test_resolution_time_is_submission_to_first_resolved(
    client: TestClient, world: dict[str, Any]
) -> None:
    resolution = analytics(client, world)["resolution"]
    # Reports 1, 2, 3: 2 h, 10 h (first resolved, not 40 h), 6 h.
    assert resolution == {
        "resolved_count": 3,
        "average_hours": 6.0,
        "median_hours": 6.0,
        "fastest_hours": 2.0,
        "slowest_hours": 10.0,
    }
    assert analytics(client, world)["reopened_count"] == 1


def test_counts_by_week_day_and_month(client: TestClient, world: dict[str, Any]) -> None:
    weekly = analytics(client, world)
    assert weekly["period"] == "week"
    assert [(p["period_start"], p["count"]) for p in weekly["by_period"]] == [
        ("2026-11-02", 2),
        ("2026-11-09", 2),
        ("2026-11-30", 1),
    ]
    monthly = analytics(client, world, period="month")["by_period"]
    assert [(p["period_start"], p["count"]) for p in monthly] == [
        ("2026-11-01", 4),
        ("2026-12-01", 1),
    ]
    daily = analytics(client, world, period="day")["by_period"]
    assert [p["period_start"] for p in daily] == [
        "2026-11-02",
        "2026-11-03",
        "2026-11-10",
        "2026-11-11",
        "2026-12-02",
    ]


def test_filters_by_category_location_and_dates(client: TestClient, world: dict[str, Any]) -> None:
    lighting = analytics(client, world, category_id=str(world["lighting"]))
    assert lighting["total"] == 2
    assert lighting["resolution"]["average_hours"] == 6.0  # (2 + 10) / 2
    assert counts(lighting["by_location"]) == {"Library": 2}

    gym = analytics(client, world, location_id=str(world["gym"]))
    assert gym["total"] == 2
    assert gym["resolution"]["resolved_count"] == 1
    assert gym["reopened_count"] == 0

    # Both ends are inclusive days.
    first_week = analytics(client, world, **{"from": "2026-11-02", "to": "2026-11-03"})
    assert first_week["total"] == 2
    later = analytics(client, world, **{"from": "2026-11-04"})
    assert later["total"] == 3

    both = analytics(
        client, world, category_id=str(world["plumbing"]), location_id=str(world["library"])
    )
    assert both["total"] == 1
    assert both["resolution"]["resolved_count"] == 0
    assert both["resolution"]["average_hours"] is None


def test_no_reports_gives_zeros_not_errors(client: TestClient, world: dict[str, Any]) -> None:
    body = analytics(client, world, **{"from": "2030-01-01"})
    assert body["total"] == 0
    assert all(s["count"] == 0 for s in body["by_status"])
    assert body["by_category"] == []
    assert body["by_period"] == []
    assert body["resolution"]["resolved_count"] == 0


def test_bad_filters_are_rejected(client: TestClient, world: dict[str, Any]) -> None:
    headers = auth_as(world["admin"])
    for params in (
        {"from": "2026-11-10", "to": "2026-11-01"},
        {"period": "year"},
        {"from": "yesterday"},
        {"category_id": "not-a-uuid"},
    ):
        assert client.get("/admin/analytics", headers=headers, params=params).status_code == 422


@pytest.mark.parametrize("user", ["staff", "student"])
def test_only_administrators_see_analytics(
    client: TestClient, world: dict[str, Any], user: str
) -> None:
    assert client.get("/admin/analytics", headers=auth_as(world[user])).status_code == 403


def test_analytics_need_a_signed_in_user(client: TestClient) -> None:
    assert client.get("/admin/analytics").status_code == 401


def test_figures_follow_the_data_with_no_stored_counters(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    before = analytics(client, world)["total"]
    add_report(db, location=world["gym"], category=world["lighting"], submitted=T0)
    assert analytics(client, world)["total"] == before + 1
