"""Report resolution and reopening (LS-22; US-10, US-05, US-04, RC-03, RC-12)."""

from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db as app_db
from app.main import app
from app.notifications import InAppChannel, deliver_pending, get_notifier
from tests.conftest import add_member, auth_as, create_location, create_team, create_user
from tests.test_duplicates import make_report

Db = psycopg.Connection[Any]


class NullNotifier:
    def notify(self) -> None:
        pass


@pytest.fixture
def world(client: TestClient, db: Db) -> dict[str, Any]:
    app.dependency_overrides[get_notifier] = NullNotifier
    location = create_location(db, "Library")
    team = create_team(db, "Team A")
    report = make_report(db, location, team=team)
    db.execute("update public.reports set status = 'in_progress' where id = %s", (report,))
    student = db.execute(
        "select submitter_id from public.reports where id = %s", (report,)
    ).fetchone()["submitter_id"]
    staff, other_staff = create_user(db, "staff"), create_user(db, "staff")
    add_member(db, team, staff)
    add_member(db, create_team(db, "Team B"), other_staff)
    return {
        "report": report,
        "team": team,
        "student": student,
        "other_student": create_user(db),
        "staff": staff,
        "other_staff": other_staff,
        "admin": create_user(db, "administrator"),
    }


def resolve(
    client: TestClient, w: dict[str, Any], user: str = "staff", note: Any = "Fixed."
) -> Any:
    return client.post(
        f"/reports/{w['report']}/status",
        headers=auth_as(w[user]),
        json={"status": "resolved", "note": note},
    )


def reopen(client: TestClient, w: dict[str, Any], user: str = "student", reason: Any = None) -> Any:
    return client.post(
        f"/reports/{w['report']}/reopen", headers=auth_as(w[user]), json={"reason": reason}
    )


def details(client: TestClient, w: dict[str, Any], user: str = "student") -> dict[str, Any]:
    response = client.get(f"/reports/{w['report']}", headers=auth_as(w[user]))
    assert response.status_code == 200
    return response.json()


def current_status(db: Db, w: dict[str, Any]) -> str:
    return db.execute(
        "select status::text as s from public.reports where id = %s", (w["report"],)
    ).fetchone()["s"]


# --- Resolving -----------------------------------------------------------------


@pytest.mark.parametrize("note", [None, "", "   "])
def test_resolving_needs_a_resolution_note(
    client: TestClient, db: Db, world: dict[str, Any], note: Any
) -> None:
    response = resolve(client, world, note=note)
    assert response.status_code == 422
    assert current_status(db, world) == "in_progress"


def test_staff_resolve_and_the_student_sees_how(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    assert resolve(client, world, note="  Replaced the broken bulb. ").status_code == 200
    report = details(client, world)
    assert report["status"] == "resolved"
    assert report["resolution"]["note"] == "Replaced the broken bulb."
    assert report["resolution"]["resolved_at"]
    assert report["can_reopen"] is True
    entry = db.execute(
        "select actor_id from public.status_history"
        " where report_id = %s and to_status = 'resolved'",
        (world["report"],),
    ).fetchone()
    assert entry["actor_id"] == world["staff"]


@pytest.mark.parametrize("user", ["other_staff", "student"])
def test_only_staff_handling_the_report_can_resolve_it(
    client: TestClient, db: Db, world: dict[str, Any], user: str
) -> None:
    assert resolve(client, world, user).status_code in (403, 404)
    assert current_status(db, world) == "in_progress"


def test_there_is_no_resolution_before_it_is_resolved(
    client: TestClient, world: dict[str, Any]
) -> None:
    report = details(client, world)
    assert report["resolution"] is None
    assert report["can_reopen"] is False


def test_the_resolution_stays_visible_once_closed(
    client: TestClient, world: dict[str, Any]
) -> None:
    resolve(client, world, note="Replaced the broken bulb.")
    client.post(
        f"/reports/{world['report']}/status",
        headers=auth_as(world["staff"]),
        json={"status": "closed"},
    )
    report = details(client, world)
    assert report["status"] == "closed"
    assert report["resolution"]["note"] == "Replaced the broken bulb."
    assert report["can_reopen"] is False


# --- Reopening -----------------------------------------------------------------


def test_the_student_reopens_their_resolved_report(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    resolve(client, world)
    response = reopen(client, world, reason="  The light is still flickering. ")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["status"] == "reopened"
    assert body["can_reopen"] is False
    assert body["resolution"] is None
    last = body["history"][-1]
    assert (last["from_status"], last["to_status"]) == ("resolved", "reopened")
    assert last["note"] == "The light is still flickering."

    entry = db.execute(
        "select actor_id from public.status_history"
        " where report_id = %s and to_status = 'reopened'",
        (world["report"],),
    ).fetchone()
    assert entry["actor_id"] == world["student"]


@pytest.mark.parametrize("user", ["other_student", "staff", "admin"])
def test_nobody_else_can_reopen_it(
    client: TestClient, db: Db, world: dict[str, Any], user: str
) -> None:
    resolve(client, world)
    assert reopen(client, world, user).status_code == (404 if user == "other_student" else 403)
    assert current_status(db, world) == "resolved"
    assert details(client, world)["can_reopen"]


@pytest.mark.parametrize("status", ["submitted", "assigned", "in_progress", "reopened"])
def test_only_a_resolved_report_can_be_reopened(
    client: TestClient, db: Db, world: dict[str, Any], status: str
) -> None:
    db.execute(
        "update public.reports set status = %s::public.report_status where id = %s",
        (status, world["report"]),
    )
    response = reopen(client, world)
    assert response.status_code == 409
    assert response.json()["detail"] == "Only a resolved report can be reopened."
    assert current_status(db, world) == status


def test_a_closed_report_cannot_be_reopened(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    db.execute("update public.reports set status = 'closed' where id = %s", (world["report"],))
    response = reopen(client, world)
    assert response.status_code == 409
    assert "submit a new report" in response.json()["detail"]
    assert current_status(db, world) == "closed"


def test_a_long_reason_is_rejected(client: TestClient, world: dict[str, Any]) -> None:
    resolve(client, world)
    assert reopen(client, world, reason="x" * 501).status_code == 422


def test_reopening_needs_a_signed_in_user(client: TestClient, world: dict[str, Any]) -> None:
    assert client.post(f"/reports/{world['report']}/reopen", json={}).status_code == 401


# --- The whole loop --------------------------------------------------------------


def test_resolve_notify_reopen_and_back_in_the_team_queue(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    resolve(client, world, note="Replaced the broken bulb.")
    deliver_pending(app_db.connection, InAppChannel())

    # The student is told it is resolved, with the resolution note.
    [notice] = client.get("/notifications/mine", headers=auth_as(world["student"])).json()
    assert (notice["to_status"], notice["note"]) == ("resolved", "Replaced the broken bulb.")

    assert reopen(client, world, reason="Still flickering.").status_code == 200
    deliver_pending(app_db.connection, InAppChannel())
    # Their own reopening does not notify them.
    assert len(client.get("/notifications/mine", headers=auth_as(world["student"])).json()) == 1

    # It is back in the same team's queue as Reopened, and staff can work it again.
    queue = client.get("/staff/queue", headers=auth_as(world["staff"])).json()
    [item] = [entry for entry in queue if entry["id"] == str(world["report"])]
    assert item["status"] == "reopened"
    assert client.get("/staff/queue", headers=auth_as(world["other_staff"])).json() == []
    view = client.get(f"/reports/{world['report']}/workflow", headers=auth_as(world["staff"]))
    assert view.json()["next_statuses"] == ["in_progress"]
    response = client.post(
        f"/reports/{world['report']}/status",
        headers=auth_as(world["staff"]),
        json={"status": "in_progress"},
    )
    assert response.status_code == 200
