"""Report assignment and status transitions (LS-20; US-09, US-03, RC-01, RC-03, RC-12, RISK-02)."""

from itertools import product
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.workflow import STATUSES, TRANSITIONS, is_allowed, next_statuses
from tests.conftest import add_member, auth_as, create_location, create_team, create_user
from tests.test_duplicates import make_report

Db = psycopg.Connection[Any]

STAFF_ALLOWED = {
    ("assigned", "in_progress"),
    ("in_progress", "resolved"),
    ("resolved", "closed"),
    ("reopened", "in_progress"),
}
STUDENT_ALLOWED = {("resolved", "reopened")}


# --- The transition table ----------------------------------------------------------


@pytest.mark.parametrize(("from_status", "to_status"), list(product(STATUSES, STATUSES)))
def test_every_transition_is_allowed_or_refused_as_designed(
    from_status: str, to_status: str
) -> None:
    pair = (from_status, to_status)
    assert is_allowed("staff", from_status, to_status) is (pair in STAFF_ALLOWED)
    assert is_allowed("student", from_status, to_status) is (pair in STUDENT_ALLOWED)


def test_closed_is_final_and_routing_alone_moves_submitted() -> None:
    for actor in TRANSITIONS:
        assert next_statuses(actor, "closed") == []
        assert next_statuses(actor, "submitted") == []
    assert next_statuses("staff", "resolved") == ["closed"]


def test_unknown_statuses_are_never_allowed() -> None:
    assert not is_allowed("staff", "assigned", "done")
    assert not is_allowed("staff", "done", "in_progress")


# --- Endpoints -----------------------------------------------------------------


@pytest.fixture
def world(db: Db) -> dict[str, Any]:
    location = create_location(db, "Library")
    team_a, team_b = create_team(db, "Team A"), create_team(db, "Team B")
    report = make_report(db, location, team=team_a)
    db.execute("update public.reports set status = 'assigned' where id = %s", (report,))
    submitter = db.execute(
        "select submitter_id from public.reports where id = %s", (report,)
    ).fetchone()["submitter_id"]
    staff_a, staff_a2, staff_b = (create_user(db, "staff") for _ in range(3))
    add_member(db, team_a, staff_a)
    add_member(db, team_a, staff_a2)
    add_member(db, team_b, staff_b)
    db.execute("update public.profiles set display_name = 'Alex' where id = %s", (staff_a,))
    review_team = create_team(db, "Review")
    db.execute("update public.teams set is_manual_review = true where id = %s", (review_team,))
    return {
        "report": report,
        "student": submitter,
        "other_student": create_user(db),
        "team_a": team_a,
        "team_b": team_b,
        "review_team": review_team,
        "staff_a": staff_a,
        "staff_a2": staff_a2,
        "staff_b": staff_b,
        "admin": create_user(db, "administrator"),
    }


def set_status(client: TestClient, w: dict[str, Any], user: str, to: str, note: Any = None) -> Any:
    body = {"status": to} if note is None else {"status": to, "note": note}
    return client.post(f"/reports/{w['report']}/status", headers=auth_as(w[user]), json=body)


def set_assignee(client: TestClient, w: dict[str, Any], user: str, assignee: Any) -> Any:
    return client.put(
        f"/reports/{w['report']}/assignee",
        headers=auth_as(w[user]),
        json={"user_id": str(assignee) if assignee else None},
    )


def set_team(client: TestClient, w: dict[str, Any], user: str, team: Any, note: Any = None) -> Any:
    return client.put(
        f"/reports/{w['report']}/team",
        headers=auth_as(w[user]),
        json={"team_id": str(team), "note": note},
    )


def row(db: Db, report: UUID) -> dict[str, Any]:
    found = db.execute(
        "select status::text as status, assigned_team_id, assigned_to from public.reports"
        " where id = %s",
        (report,),
    ).fetchone()
    assert found is not None
    return found


def status_history(db: Db, report: UUID) -> list[dict[str, Any]]:
    return db.execute(
        "select from_status::text as from_status, to_status::text as to_status, actor_id, note,"
        " created_at from public.status_history where report_id = %s order by created_at, id",
        (report,),
    ).fetchall()


def assignment_history(db: Db, report: UUID) -> list[dict[str, Any]]:
    return db.execute(
        "select from_team_id, to_team_id, from_assignee_id, to_assignee_id, actor_id, note,"
        " created_at from public.assignment_history where report_id = %s order by created_at, id",
        (report,),
    ).fetchall()


def test_staff_move_a_report_through_the_whole_workflow(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    for to in ("in_progress", "resolved", "closed"):
        note = "Replaced the bulb." if to == "resolved" else None
        response = set_status(client, world, "staff_a", to, note)
        assert response.status_code == 200, response.text
        assert response.json()["status"] == to
    assert row(db, world["report"])["status"] == "closed"
    assert [(h["from_status"], h["to_status"]) for h in status_history(db, world["report"])] == [
        ("assigned", "in_progress"),
        ("in_progress", "resolved"),
        ("resolved", "closed"),
    ]


def test_each_status_change_records_the_actor_the_time_and_the_note(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    response = set_status(client, world, "staff_a", "in_progress", "  A technician is on the way. ")
    assert response.status_code == 200
    [entry] = status_history(db, world["report"])
    assert entry["actor_id"] == world["staff_a"]
    assert entry["note"] == "A technician is on the way."
    assert entry["created_at"] is not None


def test_a_reopened_report_can_be_worked_again(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    db.execute("update public.reports set status = 'reopened' where id = %s", (world["report"],))
    assert set_status(client, world, "admin", "in_progress").status_code == 200


@pytest.mark.parametrize(
    ("current", "to"),
    [
        ("assigned", "resolved"),
        ("assigned", "closed"),
        ("assigned", "submitted"),
        ("in_progress", "assigned"),
        ("in_progress", "closed"),
        ("resolved", "in_progress"),
        ("resolved", "reopened"),  # the student's action (LS-22), never staff's
        ("closed", "in_progress"),
        ("closed", "reopened"),
        ("submitted", "in_progress"),
        ("in_progress", "in_progress"),
    ],
)
def test_disallowed_transitions_are_refused_and_change_nothing(
    client: TestClient, db: Db, world: dict[str, Any], current: str, to: str
) -> None:
    db.execute(
        "update public.reports set status = %s::public.report_status where id = %s",
        (current, world["report"]),
    )
    response = set_status(client, world, "admin", to)
    assert response.status_code == 409
    assert (
        response.json()["detail"] == "That status change is not allowed for this report right now."
    )
    assert row(db, world["report"])["status"] == current
    assert status_history(db, world["report"]) == []


def test_an_unknown_status_or_a_long_note_is_rejected(
    client: TestClient, world: dict[str, Any]
) -> None:
    assert set_status(client, world, "staff_a", "done").status_code == 422
    assert set_status(client, world, "staff_a", "in_progress", "x" * 501).status_code == 422


@pytest.mark.parametrize("user", ["staff_b", "student", "other_student"])
def test_people_who_do_not_handle_the_report_cannot_change_it(
    client: TestClient, db: Db, world: dict[str, Any], user: str
) -> None:
    expected = 404 if user == "staff_b" else 403
    assert set_status(client, world, user, "in_progress").status_code == expected
    assert set_assignee(client, world, user, world[user]).status_code == expected
    assert set_team(client, world, user, world["team_b"]).status_code == expected
    path = f"/reports/{world['report']}/workflow"
    assert client.get(path, headers=auth_as(world[user])).status_code == expected
    assert row(db, world["report"]) == {
        "status": "assigned",
        "assigned_team_id": world["team_a"],
        "assigned_to": None,
    }
    assert status_history(db, world["report"]) == []
    assert assignment_history(db, world["report"]) == []


def test_changes_need_a_signed_in_user(client: TestClient, world: dict[str, Any]) -> None:
    path = f"/reports/{world['report']}/status"
    assert client.post(path, json={"status": "in_progress"}).status_code == 401


def test_a_report_in_manual_review_must_be_routed_first(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    db.execute(
        "update public.reports set review_reason = 'uncertain', assigned_team_id = %s"
        " where id = %s",
        (world["review_team"], world["report"]),
    )
    add_member(db, world["review_team"], world["staff_a"])
    for response in (
        set_status(client, world, "staff_a", "in_progress"),
        set_assignee(client, world, "staff_a", world["staff_a"]),
        set_team(client, world, "staff_a", world["team_b"]),
    ):
        assert response.status_code == 409
        assert "manual review" in response.json()["detail"]
    view = client.get(f"/reports/{world['report']}/workflow", headers=auth_as(world["staff_a"]))
    assert view.json()["in_manual_review"] is True
    assert view.json()["next_statuses"] == []
    assert view.json()["can_change_assignment"] is False


def test_staff_accept_a_report_and_can_assign_or_release_it(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    response = set_assignee(client, world, "staff_a", world["staff_a"])
    assert response.status_code == 200, response.text
    assert response.json()["assignee"] == {"id": str(world["staff_a"]), "name": "Alex"}
    assert row(db, world["report"])["assigned_to"] == world["staff_a"]

    assert set_assignee(client, world, "admin", world["staff_a2"]).status_code == 200
    assert set_assignee(client, world, "staff_a2", None).status_code == 200
    assert row(db, world["report"])["assigned_to"] is None

    history = assignment_history(db, world["report"])
    assert [(h["from_assignee_id"], h["to_assignee_id"], h["actor_id"]) for h in history] == [
        (None, world["staff_a"], world["staff_a"]),
        (world["staff_a"], world["staff_a2"], world["admin"]),
        (world["staff_a2"], None, world["staff_a2"]),
    ]
    assert all(h["to_team_id"] == world["team_a"] for h in history)
    # Assignment is not a status change, and the student is never told who has it.
    assert row(db, world["report"])["status"] == "assigned"
    assert status_history(db, world["report"]) == []


def test_assigning_the_same_person_again_records_nothing(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    set_assignee(client, world, "staff_a", world["staff_a"])
    assert set_assignee(client, world, "staff_a", world["staff_a"]).status_code == 200
    assert len(assignment_history(db, world["report"])) == 1


@pytest.mark.parametrize("who", ["staff_b", "admin", "student"])
def test_only_staff_on_the_reports_team_can_be_assigned(
    client: TestClient, db: Db, world: dict[str, Any], who: str
) -> None:
    response = set_assignee(client, world, "staff_a", world[who])
    assert response.status_code == 422
    assert response.json()["detail"] == "Choose a staff member on this report's team."
    assert row(db, world["report"])["assigned_to"] is None


@pytest.mark.parametrize("current", ["resolved", "closed"])
def test_who_handles_a_finished_report_cannot_change(
    client: TestClient, db: Db, world: dict[str, Any], current: str
) -> None:
    db.execute(
        "update public.reports set status = %s::public.report_status where id = %s",
        (current, world["report"]),
    )
    assert set_assignee(client, world, "staff_a", world["staff_a"]).status_code == 409
    assert set_team(client, world, "staff_a", world["team_b"]).status_code == 409


def test_staff_send_a_report_to_another_team(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    set_assignee(client, world, "staff_a", world["staff_a"])
    set_status(client, world, "staff_a", "in_progress")

    response = set_team(client, world, "staff_a", world["team_b"], "This is a plumbing leak.")
    assert response.status_code == 200, response.text
    assert row(db, world["report"]) == {
        "status": "assigned",
        "assigned_team_id": world["team_b"],
        "assigned_to": None,
    }
    last = assignment_history(db, world["report"])[-1]
    assert (last["from_team_id"], last["to_team_id"]) == (world["team_a"], world["team_b"])
    assert (last["from_assignee_id"], last["to_assignee_id"]) == (world["staff_a"], None)
    assert (last["actor_id"], last["note"]) == (world["staff_a"], "This is a plumbing leak.")
    # The student sees it is assigned again, without the staff-only reason.
    status_entry = status_history(db, world["report"])[-1]
    assert (status_entry["from_status"], status_entry["to_status"]) == ("in_progress", "assigned")
    assert status_entry["note"] is None

    # The old team loses the report; the new team has it.
    path = f"/reports/{world['report']}/workflow"
    assert client.get(path, headers=auth_as(world["staff_a"])).status_code == 404
    assert client.get(path, headers=auth_as(world["staff_b"])).status_code == 200


def test_a_report_can_only_go_to_another_active_working_team(
    client: TestClient, db: Db, world: dict[str, Any]
) -> None:
    inactive = create_team(db, "Old team")
    db.execute("update public.teams set is_active = false where id = %s", (inactive,))
    cases = [
        (world["team_a"], "The report is already with that team."),
        (world["review_team"], "Choose the team that should handle the report, not manual review."),
        (inactive, "Choose an active team."),
        (UUID(int=1), "Choose an active team."),
    ]
    for team, detail in cases:
        response = set_team(client, world, "staff_a", team)
        assert response.status_code == 422
        assert response.json()["detail"] == detail
    assert row(db, world["report"])["assigned_team_id"] == world["team_a"]
    assert assignment_history(db, world["report"]) == []


def test_the_workflow_view_shows_what_staff_can_do_next(
    client: TestClient, world: dict[str, Any]
) -> None:
    set_assignee(client, world, "staff_a", world["staff_a"])
    view = client.get(f"/reports/{world['report']}/workflow", headers=auth_as(world["admin"]))
    assert view.status_code == 200
    body = view.json()
    assert body["status"] == "assigned"
    assert body["team"] == {"id": str(world["team_a"]), "name": "Team A"}
    assert body["next_statuses"] == ["in_progress"]
    assert body["can_change_assignment"] is True
    assert {member["id"] for member in body["team_members"]} == {
        str(world["staff_a"]),
        str(world["staff_a2"]),
    }
    [change] = body["history"]
    assert change["from_assignee"] is None
    assert change["to_assignee"] == "Alex"
    assert change["actor"] == "Alex"
    assert change["to_team"] == "Team A"


def test_the_student_sees_the_new_status_and_note_but_not_who_made_it(
    client: TestClient, world: dict[str, Any]
) -> None:
    set_assignee(client, world, "staff_a", world["staff_a"])
    set_status(client, world, "staff_a", "in_progress", "We are fixing it today.")
    details = client.get(f"/reports/{world['report']}", headers=auth_as(world["student"])).json()
    assert details["status"] == "in_progress"
    assert details["history"][-1]["to_status"] == "in_progress"
    assert details["history"][-1]["note"] == "We are fixing it today."
    text = str(details)
    assert str(world["staff_a"]) not in text
    assert "Alex" not in text
    assert "Team A" not in text
