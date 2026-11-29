"""Student status notifications (LS-21; US-04, RC-12, RC-10, RISK-06, SDD §5.5 step 9)."""

import time
from typing import Any
from uuid import UUID

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import db as app_db
from app.main import app
from app.notifications import (
    InAppChannel,
    NotificationWorker,
    PendingNotification,
    deliver_next,
    deliver_pending,
    get_notifier,
    record_status_change,
)
from tests.conftest import add_member, auth_as, create_location, create_team, create_user
from tests.test_duplicates import make_report

Db = psycopg.Connection[Any]


class FailingChannel:
    name = "in_app"

    def deliver(self, notification: PendingNotification) -> None:
        raise ConnectionError("provider unreachable")


class RecordingNotifier:
    """Checks, at the moment it is told, that the notification is already committed."""

    def __init__(self, db: Db) -> None:
        self._db = db
        self.pending_at_notify: list[int] = []

    def notify(self) -> None:
        # `db` is a separate autocommit connection: it only sees committed rows.
        row = self._db.execute(
            "select count(*) as n from public.notifications where delivery_state = 'pending'"
        ).fetchone()
        self.pending_at_notify.append(int(row["n"]))


@pytest.fixture
def notifier(client: TestClient, db: Db) -> RecordingNotifier:
    recording = RecordingNotifier(db)
    app.dependency_overrides[get_notifier] = lambda: recording
    return recording


@pytest.fixture
def world(db: Db) -> dict[str, Any]:
    location = create_location(db, "Library")
    team = create_team(db, "Team A")
    report = make_report(db, location, team=team)
    db.execute("update public.reports set status = 'assigned' where id = %s", (report,))
    student = db.execute(
        "select submitter_id from public.reports where id = %s", (report,)
    ).fetchone()["submitter_id"]
    staff = create_user(db, "staff")
    add_member(db, team, staff)
    return {
        "report": report,
        "student": student,
        "other_student": create_user(db),
        "staff": staff,
        "admin": create_user(db, "administrator"),
        "location": location,
        "team": team,
    }


def notifications(db: Db) -> list[dict[str, Any]]:
    return db.execute(
        "select n.*, n.delivery_state::text as state, h.to_status::text as to_status"
        " from public.notifications n"
        " left join public.status_history h on h.id = n.status_history_id"
        " order by n.created_at, n.id"
    ).fetchall()


def start_work(client: TestClient, w: dict[str, Any], note: str | None = None) -> Any:
    return client.post(
        f"/reports/{w['report']}/status",
        headers=auth_as(w["staff"]),
        json={"status": "in_progress", "note": note},
    )


def deliver_all(channel: Any = None) -> int:
    return deliver_pending(app_db.connection, channel or InAppChannel())


# --- Records come only from saved status changes ---------------------------------


def test_a_staff_status_change_creates_a_notification_for_the_student(
    client: TestClient, db: Db, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    assert start_work(client, world).status_code == 200
    [created] = notifications(db)
    assert created["recipient_id"] == world["student"]
    assert created["report_id"] == world["report"]
    assert created["to_status"] == "in_progress"
    assert (created["event_type"], created["channel"], created["state"]) == (
        "status_changed",
        "in_app",
        "pending",
    )
    # Delivery is woken only after the change and its notification were committed.
    assert notifier.pending_at_notify == [1]


def test_routing_by_the_system_notifies_the_student(db: Db, world: dict[str, Any]) -> None:
    with app_db.connection() as conn:
        record_status_change(
            conn, world["report"], from_status="submitted", to_status="assigned", actor_id=None
        )
    assert [n["to_status"] for n in notifications(db)] == ["assigned"]


def test_changes_the_student_made_themselves_are_not_notified(
    db: Db, world: dict[str, Any]
) -> None:
    with app_db.connection() as conn:
        record_status_change(
            conn,
            world["report"],
            from_status="resolved",
            to_status="reopened",
            actor_id=world["student"],
        )
    assert notifications(db) == []


def test_a_change_that_is_not_saved_creates_no_notification(db: Db, world: dict[str, Any]) -> None:
    with pytest.raises(RuntimeError), app_db.connection() as conn:
        record_status_change(
            conn, world["report"], from_status="assigned", to_status="in_progress", actor_id=None
        )
        raise RuntimeError("the request failed after the change")
    assert notifications(db) == []


def test_a_refused_status_change_creates_no_notification(
    client: TestClient, db: Db, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    response = client.post(
        f"/reports/{world['report']}/status",
        headers=auth_as(world["staff"]),
        json={"status": "closed"},
    )
    assert response.status_code == 409
    assert notifications(db) == []
    assert notifier.pending_at_notify == []


def test_sending_a_report_to_another_team_notifies_only_when_the_status_changes(
    client: TestClient, db: Db, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    other = create_team(db, "Team B")
    path = f"/reports/{world['report']}/team"
    headers = auth_as(world["staff"])
    # Still Assigned: the student's view does not change, so nothing is sent.
    assert client.put(path, headers=headers, json={"team_id": str(other)}).status_code == 200
    assert notifications(db) == []

    add_member(db, other, world["staff"])
    start_work(client, world)
    assert (
        client.put(path, headers=headers, json={"team_id": str(world["team"])}).status_code == 200
    )
    assert [n["to_status"] for n in notifications(db)] == ["in_progress", "assigned"]


# --- Delivery ------------------------------------------------------------------


def test_delivery_marks_notifications_sent(
    client: TestClient, db: Db, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    start_work(client, world)
    assert deliver_all() == 1
    [sent] = notifications(db)
    assert sent["state"] == "sent"
    assert sent["attempted_at"] is not None
    assert sent["failure_reason"] is None
    assert deliver_all() == 0  # Nothing is delivered twice.


def test_a_failed_delivery_is_recorded_and_never_changes_the_status(
    client: TestClient, db: Db, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    start_work(client, world, "On our way.")
    assert deliver_all(FailingChannel()) == 1

    [failed] = notifications(db)
    assert failed["state"] == "failed"
    assert failed["failure_reason"] == "provider unreachable"
    assert failed["attempted_at"] is not None
    # The saved status and its history are untouched, and the student still sees them.
    details = client.get(f"/reports/{world['report']}", headers=auth_as(world["student"])).json()
    assert details["status"] == "in_progress"
    assert details["history"][-1] == {**details["history"][-1], "to_status": "in_progress"}
    assert details["history"][-1]["note"] == "On our way."
    # A failed notification is not offered as delivered.
    mine = client.get("/notifications/mine", headers=auth_as(world["student"])).json()
    assert mine == []


def test_one_failure_does_not_stop_the_others(db: Db, world: dict[str, Any]) -> None:
    with app_db.connection() as conn:
        for to in ("in_progress", "resolved"):
            record_status_change(
                conn, world["report"], from_status=None, to_status=to, actor_id=None
            )

    calls: list[str] = []

    class FailFirst:
        name = "in_app"

        def deliver(self, notification: PendingNotification) -> None:
            calls.append(notification.to_status)
            if len(calls) == 1:
                raise TimeoutError()

    assert deliver_all(FailFirst()) == 2
    # Created in one transaction, so they share a time; either may go first.
    outcome = {n["to_status"]: (n["state"], n["failure_reason"]) for n in notifications(db)}
    assert outcome[calls[0]] == ("failed", "TimeoutError")
    assert outcome[calls[1]] == ("sent", None)


def test_staff_can_see_whether_the_student_was_notified(
    client: TestClient, db: Db, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    start_work(client, world)
    deliver_all(FailingChannel())
    view = client.get(f"/reports/{world['report']}/workflow", headers=auth_as(world["staff"]))
    [update] = view.json()["student_updates"]
    assert update["to_status"] == "in_progress"
    assert update["delivery_state"] == "failed"
    assert update["failure_reason"] == "provider unreachable"


def test_the_background_worker_delivers_when_woken(db: Db, world: dict[str, Any]) -> None:
    with app_db.connection() as conn:
        record_status_change(
            conn, world["report"], from_status="assigned", to_status="in_progress", actor_id=None
        )
    worker = NotificationWorker(channel=InAppChannel(), connect=app_db.connection, poll_seconds=60)
    worker.start()
    try:
        worker.notify()
        for _ in range(100):
            if notifications(db)[0]["state"] == "sent":
                break
            time.sleep(0.05)
    finally:
        worker.stop()
    assert notifications(db)[0]["state"] == "sent"


def test_deliver_next_does_nothing_when_nothing_is_pending(db: Db) -> None:
    with app_db.connection() as conn:
        assert deliver_next(conn, InAppChannel()) is None


# --- The student's notifications -------------------------------------------------


def notify_twice(client: TestClient, world: dict[str, Any]) -> None:
    start_work(client, world, "A technician is on the way.")
    client.post(
        f"/reports/{world['report']}/status",
        headers=auth_as(world["staff"]),
        json={"status": "resolved", "note": "Replaced the bulb."},
    )
    deliver_all()


def test_the_student_sees_their_notifications_newest_first(
    client: TestClient, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    notify_twice(client, world)
    response = client.get("/notifications/mine", headers=auth_as(world["student"]))
    assert response.status_code == 200
    body = response.json()
    assert [(n["to_status"], n["read"]) for n in body] == [
        ("resolved", False),
        ("in_progress", False),
    ]
    assert body[1]["note"] == "A technician is on the way."
    assert body[0]["report_id"] == str(world["report"])
    assert body[0]["reference_code"].startswith("RPT-")
    # Never who made the change, or which team has it.
    assert str(world["staff"]) not in str(body)
    assert "Team A" not in str(body)


def test_unread_count_and_marking_as_read(
    client: TestClient, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    notify_twice(client, world)
    headers = auth_as(world["student"])
    assert client.get("/notifications/unread-count", headers=headers).json() == {"count": 2}

    newest = client.get("/notifications/mine", headers=headers).json()[0]
    assert client.post(f"/notifications/{newest['id']}/read", headers=headers).status_code == 200
    assert client.get("/notifications/unread-count", headers=headers).json() == {"count": 1}

    assert client.post("/notifications/read-all", headers=headers).json() == {"count": 0}
    assert client.get("/notifications/unread-count", headers=headers).json() == {"count": 0}
    assert all(n["read"] for n in client.get("/notifications/mine", headers=headers).json())


def test_nobody_else_sees_or_changes_a_students_notifications(
    client: TestClient, world: dict[str, Any], notifier: RecordingNotifier
) -> None:
    notify_twice(client, world)
    newest = client.get("/notifications/mine", headers=auth_as(world["student"])).json()[0]
    for user in ("other_student", "staff", "admin"):
        headers = auth_as(world[user])
        assert client.get("/notifications/mine", headers=headers).json() == []
        assert client.get("/notifications/unread-count", headers=headers).json() == {"count": 0}
        response = client.post(f"/notifications/{newest['id']}/read", headers=headers)
        assert response.status_code == 404
        client.post("/notifications/read-all", headers=headers)
    assert client.get("/notifications/unread-count", headers=auth_as(world["student"])).json() == {
        "count": 2
    }


def test_notifications_need_a_signed_in_user(client: TestClient) -> None:
    assert client.get("/notifications/mine").status_code == 401
    assert client.post(f"/notifications/{UUID(int=1)}/read").status_code == 401
