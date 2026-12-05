"""End-to-end flows (LS-25; US-01–US-13, DD-08, DD-10, SDD §5.5).

Each test is one whole journey through the real backend: the same HTTP
endpoints the app calls, the real migrations on a throwaway Postgres, the real
background steps (AI analysis worker, routing, duplicate detection,
notification delivery). Only the outside services are stand-ins: a scripted
mock AI and fake photo storage. No real AI or Supabase project is contacted.

The per-feature files test each step in depth; these check that the steps
work together, in order, as a student, staff member, and administrator would
use them.
"""

from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db as app_db
from app.ai.mock import MockProvider, always_fail, mock_output
from app.analysis import process_next
from app.config import get_settings
from app.duplicates import detect_duplicates
from app.notifications import InAppChannel, deliver_pending
from tests.conftest import (
    FakeStorage,
    add_member,
    auth_as,
    create_location,
    create_team,
    create_user,
)
from tests.test_analysis import _agreeing_runner, jpeg
from tests.test_analysis_schema import add_category
from tests.test_routing import add_rule

Db = psycopg.Connection[Any]


def confident(category: str, **extra: Any) -> MockProvider:
    return MockProvider(
        lambda request: mock_output(
            request,
            category=category,
            confidence=0.9,
            uncertain=False,
            uncertainty_reason=None,
            **extra,
        )
    )


UNCERTAIN = MockProvider(lambda request: mock_output(request))  # mock output is uncertain
FAILING = MockProvider(always_fail("timeout", retryable=True))


@pytest.fixture
def campus(client: TestClient, db: Db, storage: FakeStorage) -> dict[str, Any]:
    """A small campus: two locations, categories, a team with a rule, a review team."""
    library, gym = create_location(db, "Library"), create_location(db, "Gym")
    lighting, other = add_category(db, "Lighting"), add_category(db, "Other campus issue")
    facilities, it_team = create_team(db, "Facilities (example)"), create_team(db, "IT (example)")
    review = create_team(db, "Manual review (example)")
    db.execute("update public.teams set is_manual_review = true where id = %s", (review,))
    rule = add_rule(db, lighting, facilities)
    staff, reviewer, it_staff = (create_user(db, "staff") for _ in range(3))
    add_member(db, facilities, staff)
    add_member(db, review, reviewer)
    add_member(db, it_team, it_staff)
    return {
        "library": library,
        "gym": gym,
        "lighting": lighting,
        "other": other,
        "facilities": facilities,
        "it_team": it_team,
        "review": review,
        "rule": rule,
        "student": create_user(db),
        "staff": staff,
        "reviewer": reviewer,
        "it_staff": it_staff,
        "admin": create_user(db, "administrator"),
    }


def snap_and_report(
    client: TestClient, storage: FakeStorage, student: UUID, location: UUID, note: str | None
) -> dict[str, Any]:
    """The student flow: get an upload ticket, upload the photo, submit (US-01)."""
    headers = auth_as(student)
    ticket = client.post(
        "/media/uploads", headers=headers, json={"content_type": "image/jpeg", "size_bytes": 900}
    )
    assert ticket.status_code == 201, ticket.text
    storage.put(ticket.json()["object_path"], data=jpeg())
    receipt = client.post(
        "/reports",
        headers=headers,
        json={"media_id": ticket.json()["media_id"], "location_id": str(location), "note": note},
    )
    assert receipt.status_code == 201, receipt.text
    return receipt.json()


def run_ai(provider: MockProvider, storage: FakeStorage, attempts: int = 2) -> None:
    """The background AI worker, run until nothing is pending (with duplicate detection)."""
    settings = get_settings()

    def find_duplicates(conn: Any, report_id: UUID) -> object:
        return detect_duplicates(
            conn,
            report_id,
            window_hours=settings.duplicate_window_hours,
            text_threshold=settings.duplicate_text_threshold,
        )

    while True:
        with app_db.connection() as conn:
            done = process_next(
                conn,
                provider=provider,
                storage=storage,
                max_attempts=attempts,
                find_duplicates=find_duplicates,
                decision=_agreeing_runner(provider),  # LS-30: a confirming bounded decision.
                sleep=lambda _: None,
            )
        if done is None:
            return


def deliver() -> None:
    deliver_pending(app_db.connection, InAppChannel())


def get(client: TestClient, user: UUID, path: str) -> Any:
    response = client.get(path, headers=auth_as(user))
    assert response.status_code == 200, f"{path}: {response.text}"
    return response.json()


def post(client: TestClient, user: UUID, path: str, body: dict[str, Any]) -> Any:
    response = client.post(path, headers=auth_as(user), json=body)
    assert response.status_code == 200, f"{path}: {response.text}"
    return response.json()


def put(client: TestClient, user: UUID, path: str, body: dict[str, Any]) -> Any:
    response = client.put(path, headers=auth_as(user), json=body)
    assert response.status_code == 200, f"{path}: {response.text}"
    return response.json()


# --- 1. The whole lifecycle ---------------------------------------------------------


def test_report_to_resolution_to_reopen_to_close(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, campus: dict[str, Any]
) -> None:
    c = campus
    # Student: Snap & Report (US-01, US-06). Saved as Submitted, with a reference code.
    receipt = snap_and_report(client, storage, c["student"], c["library"], "Light out on floor 2")
    report = receipt["id"]
    assert receipt["status"] == "submitted"
    assert receipt["reference_code"].startswith("RPT-")

    # Background: AI suggests "Lighting" confidently → routed by the rule (US-02, US-11).
    run_ai(confident("Lighting", priority="medium"), storage)

    # Student: My reports and details (US-03, US-02). AI category labelled as a suggestion.
    [mine] = get(client, c["student"], "/reports/mine")
    assert (mine["id"], mine["status"]) == (report, "assigned")
    details = get(client, c["student"], f"/reports/{report}")
    assert details["category"] == {
        "name": "Lighting",
        "source": "ai_suggestion",
        "uncertain": False,
    }

    # Staff: queue → details → AI analysis (US-07, US-08).
    [item] = get(client, c["staff"], "/staff/queue")
    assert (item["id"], item["priority"]) == (report, "medium")
    analysis = get(client, c["staff"], f"/reports/{report}/analysis")
    assert analysis["category"]["name"] == "Lighting"

    # Staff: accept, start work, resolve with a note (US-09, US-10).
    put(client, c["staff"], f"/reports/{report}/assignee", {"user_id": str(c["staff"])})
    post(client, c["staff"], f"/reports/{report}/status", {"status": "in_progress", "note": None})
    post(
        client,
        c["staff"],
        f"/reports/{report}/status",
        {"status": "resolved", "note": "Replaced the bulb."},
    )
    deliver()

    # Student: notified, sees the resolution (US-04, RC-12).
    notices = get(client, c["student"], "/notifications/mine")
    assert [n["to_status"] for n in notices] == ["resolved", "in_progress", "assigned"]
    assert notices[0]["note"] == "Replaced the bulb."
    details = get(client, c["student"], f"/reports/{report}")
    assert details["resolution"]["note"] == "Replaced the bulb."
    assert details["can_reopen"] is True

    # Student: not fixed → reopen (US-05). Back in the same team's queue.
    post(client, c["student"], f"/reports/{report}/reopen", {"reason": "Still flickering."})
    [item] = get(client, c["staff"], "/staff/queue")
    assert item["status"] == "reopened"

    # Staff: work it again, resolve, close. Closed is final.
    post(client, c["staff"], f"/reports/{report}/status", {"status": "in_progress", "note": None})
    post(
        client, c["staff"], f"/reports/{report}/status", {"status": "resolved", "note": "Rewired."}
    )
    post(client, c["staff"], f"/reports/{report}/status", {"status": "closed", "note": None})
    final = get(client, c["student"], f"/reports/{report}")
    assert final["status"] == "closed"
    assert final["can_reopen"] is False
    assert [h["to_status"] for h in final["history"]] == [
        "submitted",
        "assigned",
        "in_progress",
        "resolved",
        "reopened",
        "in_progress",
        "resolved",
        "closed",
    ]

    # Admin: trends reflect it (US-12). First resolution counts; one reopen.
    trends = get(client, c["admin"], "/admin/analytics?period=day")
    assert trends["total"] == 1
    assert trends["resolution"]["resolved_count"] == 1
    assert trends["reopened_count"] == 1
    assert {s["key"]: s["count"] for s in trends["by_status"]}["closed"] == 1


# --- 2. Failures never lose a valid report (DD-08) ------------------------------------


@pytest.mark.parametrize(
    ("provider", "reason"),
    [(FAILING, "ai_failed"), (UNCERTAIN, "uncertain")],
    ids=["ai-fails", "ai-uncertain"],
)
def test_ai_failure_or_uncertainty_goes_to_manual_review_and_is_not_lost(
    client: TestClient,
    db: Db,
    storage: FakeStorage,
    queue: Any,
    campus: dict[str, Any],
    provider: MockProvider,
    reason: str,
) -> None:
    c = campus
    report = snap_and_report(client, storage, c["student"], c["library"], "Broken door")["id"]
    run_ai(provider, storage)

    # Saved and visible to the student the whole time.
    assert get(client, c["student"], f"/reports/{report}")["status"] == "assigned"

    # A person reviews it (US-11, RC-02, RC-03).
    [waiting] = get(client, c["reviewer"], "/review-queue")
    assert (waiting["id"], waiting["review_reason"]) == (report, reason)
    post(
        client,
        c["reviewer"],
        f"/reports/{report}/route",
        {"category_id": str(c["other"]), "team_id": str(c["it_team"])},
    )
    assert get(client, c["reviewer"], "/review-queue") == []
    [item] = get(client, c["it_staff"], "/staff/queue")
    assert item["id"] == report
    assert item["category"] == {"name": "Other campus issue", "source": "staff"}


def test_a_category_with_no_routing_rule_goes_to_manual_review(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, campus: dict[str, Any]
) -> None:
    c = campus
    report = snap_and_report(client, storage, c["student"], c["gym"], "Something odd")["id"]
    run_ai(confident("Other campus issue"), storage)
    [waiting] = get(client, c["reviewer"], "/review-queue")
    assert (waiting["id"], waiting["review_reason"]) == (report, "no_matching_rule")


def test_with_ai_turned_off_reports_are_still_accepted_and_reviewed(
    client: TestClient, db: Db, storage: FakeStorage, campus: dict[str, Any]
) -> None:
    c = campus  # No `queue` fixture: AI analysis is off.
    receipt = snap_and_report(client, storage, c["student"], c["library"], "Leak")
    assert receipt["status"] == "assigned"  # straight to the review team
    [waiting] = get(client, c["reviewer"], "/review-queue")
    assert (waiting["id"], waiting["review_reason"]) == (receipt["id"], "ai_unavailable")


def test_a_failed_analysis_can_be_retried_and_then_routes_itself(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, campus: dict[str, Any]
) -> None:
    c = campus
    report = snap_and_report(client, storage, c["student"], c["library"], "Light out")["id"]
    run_ai(FAILING, storage)
    assert get(client, c["reviewer"], "/review-queue")[0]["review_reason"] == "ai_failed"

    response = client.post(f"/reports/{report}/analysis", headers=auth_as(c["reviewer"]))
    assert response.status_code in (200, 201, 202), response.text
    run_ai(confident("Lighting"), storage)
    assert get(client, c["reviewer"], "/review-queue") == []
    assert [i["id"] for i in get(client, c["staff"], "/staff/queue")] == [report]


# --- 3. Duplicates are suggestions only (US-08, RC-06) --------------------------------


def test_duplicates_are_flagged_but_never_merged_or_closed(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, campus: dict[str, Any]
) -> None:
    c = campus
    other_student = create_user(db)
    first = snap_and_report(
        client, storage, c["student"], c["library"], "The ceiling light near the stairs is out"
    )["id"]
    second = snap_and_report(
        client, storage, other_student, c["library"], "Ceiling light near the stairs is out"
    )["id"]
    run_ai(confident("Lighting"), storage)

    [candidate] = get(client, c["staff"], f"/reports/{second}/duplicates")
    assert candidate["other_report"]["id"] == first
    assert candidate["review_state"] == "pending"
    response = client.patch(
        f"/reports/{second}/duplicates/{candidate['id']}",
        headers=auth_as(c["staff"]),
        json={"review_state": "confirmed_duplicate"},
    )
    assert response.status_code == 200

    # Both reports still exist, keep their own status, and stay with their students.
    for report, student in ((first, c["student"]), (second, other_student)):
        assert get(client, student, f"/reports/{report}")["status"] == "assigned"
    assert len(get(client, c["staff"], "/staff/queue")) == 2
    # Students are never shown duplicate suggestions.
    assert (
        client.get(f"/reports/{second}/duplicates", headers=auth_as(other_student)).status_code
        == 403
    )


# --- 4. Administrator configuration changes routing (US-11, RC-04) ---------------------


def test_admin_routing_and_category_changes_take_effect_for_new_reports(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, campus: dict[str, Any]
) -> None:
    c = campus
    before = snap_and_report(client, storage, c["student"], c["library"], "Light out")["id"]
    run_ai(confident("Lighting"), storage)

    # Admin points "Lighting" at the IT team (no code change).
    response = client.patch(
        f"/admin/routing-rules/{c['rule']}",
        headers=auth_as(c["admin"]),
        json={"team_id": str(c["it_team"])},
    )
    assert response.status_code == 200, response.text
    after = snap_and_report(client, storage, c["student"], c["gym"], "Gym light out")["id"]
    run_ai(confident("Lighting"), storage)

    assert [i["id"] for i in get(client, c["staff"], "/staff/queue")] == [before]  # unchanged
    assert [i["id"] for i in get(client, c["it_staff"], "/staff/queue")] == [after]

    # Admin deactivates a category: it is no longer offered or used for routing.
    response = client.patch(
        f"/admin/categories/{c['lighting']}",
        headers=auth_as(c["admin"]),
        json={"is_active": False},
    )
    assert response.status_code == 200, response.text
    assert "Lighting" not in [x["name"] for x in get(client, c["student"], "/categories")]
    third = snap_and_report(client, storage, c["student"], c["library"], "Another light")["id"]
    run_ai(confident("Lighting"), storage)
    assert third in [w["id"] for w in get(client, c["reviewer"], "/review-queue")]


# --- 5. Students only ever see their own (RC-01), and staff only their team -------------


def test_two_students_and_two_teams_stay_apart(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, campus: dict[str, Any]
) -> None:
    c = campus
    other_student = create_user(db)
    mine = snap_and_report(client, storage, c["student"], c["library"], "Light out")["id"]
    theirs = snap_and_report(client, storage, other_student, c["gym"], "Light out too")["id"]
    run_ai(confident("Lighting"), storage)

    assert [r["id"] for r in get(client, c["student"], "/reports/mine")] == [mine]
    assert client.get(f"/reports/{theirs}", headers=auth_as(c["student"])).status_code == 404
    assert get(client, c["it_staff"], "/staff/queue") == []
    assert client.get(f"/reports/{mine}", headers=auth_as(c["it_staff"])).status_code == 404
