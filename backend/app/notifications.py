"""Student status notifications (LS-21; US-04, RC-12, RC-10, RISK-06, SDD §5.3,
§5.5 step 9, §5.7).

The report record and its status are the system of record; a notification is
only a side effect.

1. **Created with the status change.** `record_status_change` writes the
   `status_history` row and, in the same transaction, a `pending`
   notification for the student who submitted the report. If the status change
   is not saved, no notification exists; nothing else creates one. Changes the
   student made themselves (submitting, reopening) are not notified.
2. **Delivered afterwards.** `deliver_pending` hands each pending notification
   to the configured `NotificationChannel`, each in its own transaction, and
   records `sent` or `failed` with a short reason. Delivery never touches
   `reports` or `status_history`, so a failure cannot undo or change a status,
   which stays visible in the app either way.

The channel is **in-app** (project-owner decision for OQ-06, 2026-11-29): a
delivered notification appears in the student's Notifications list. Another
provider (push, email) is another `NotificationChannel`; nothing else changes.
"""

import logging
import threading
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Annotated, Protocol
from uuid import UUID

from fastapi import Depends

from app.db import Connection

logger = logging.getLogger("app.notifications")

EVENT_STATUS_CHANGED = "status_changed"
MAX_FAILURE_REASON = 200


@dataclass(frozen=True)
class PendingNotification:
    id: UUID
    report_id: UUID
    recipient_id: UUID
    to_status: str


class DeliveryError(Exception):
    """The channel could not deliver. The message is stored as the failure reason."""


class NotificationChannel(Protocol):
    @property
    def name(self) -> str: ...

    def deliver(self, notification: PendingNotification) -> None:
        """Deliver it, or raise (any exception counts as a failed delivery)."""
        ...


class InAppChannel:
    """In-app notifications: the stored record is what the student sees.

    Delivery marks it ready to show; there is no outside service to call.
    """

    name = "in_app"

    def deliver(self, notification: PendingNotification) -> None:
        pass


def record_status_change(
    db: Connection,
    report_id: object,
    *,
    from_status: object,
    to_status: str,
    actor_id: object,
    note: str | None = None,
    channel: str = InAppChannel.name,
) -> UUID:
    """Save a status change and queue the student's notification. Caller's transaction."""
    entry = db.execute(
        """
        insert into public.status_history (report_id, from_status, to_status, actor_id, note)
        values (%s, %s::public.report_status, %s::public.report_status, %s, %s)
        returning id
        """,
        (report_id, from_status, to_status, actor_id, note),
    ).fetchone()
    assert entry is not None
    # The student is told about changes other people (or the system) made.
    db.execute(
        """
        insert into public.notifications
          (report_id, recipient_id, status_history_id, event_type, channel)
        select r.id, r.submitter_id, %(entry)s, %(event)s, %(channel)s
        from public.reports r
        where r.id = %(report)s
          and r.submitter_id is distinct from %(actor)s::uuid
        on conflict do nothing
        """,
        {
            "entry": entry["id"],
            "event": EVENT_STATUS_CHANGED,
            "channel": channel,
            "report": report_id,
            "actor": actor_id,
        },
    )
    return UUID(str(entry["id"]))


def deliver_next(db: Connection, channel: NotificationChannel) -> UUID | None:
    """Deliver the oldest pending notification, if any, and record the outcome.

    Returns its id, or None when nothing is pending. Caller's transaction:
    commit after each call, so one failure never affects another notification.
    """
    row = db.execute(
        """
        select n.id, n.report_id, n.recipient_id, h.to_status::text as to_status
        from public.notifications n
        join public.status_history h on h.id = n.status_history_id
        where n.delivery_state = 'pending'
        order by n.created_at, n.id
        limit 1
        for update of n skip locked
        """
    ).fetchone()
    if row is None:
        return None
    notification = PendingNotification(**row)
    try:
        channel.deliver(notification)
    except Exception as error:
        reason = (str(error) or type(error).__name__)[:MAX_FAILURE_REASON]
        logger.warning("Notification %s was not delivered: %s", notification.id, reason)
        db.execute(
            """
            update public.notifications
            set delivery_state = 'failed', failure_reason = %s, attempted_at = now()
            where id = %s
            """,
            (reason, notification.id),
        )
    else:
        db.execute(
            """
            update public.notifications
            set delivery_state = 'sent', failure_reason = null, attempted_at = now()
            where id = %s
            """,
            (notification.id,),
        )
    return notification.id


def deliver_pending(
    connect: Callable[[], AbstractContextManager[Connection]],
    channel: NotificationChannel,
    *,
    limit: int = 100,
) -> int:
    """Deliver pending notifications one transaction each. Returns how many were handled."""
    handled = 0
    while handled < limit:
        with connect() as db:
            if deliver_next(db, channel) is None:
                return handled
        handled += 1
    return handled


# --- Background delivery -------------------------------------------------------


class Notifier(Protocol):
    def notify(self) -> None:
        """Pending notifications may be waiting (call after the change is committed)."""
        ...


class NoNotifier:
    """Delivery is not running (no database). Notifications stay pending."""

    def notify(self) -> None:
        pass


class NotificationWorker:
    """One background thread that delivers pending notifications.

    It wakes when notified after a committed status change, and also checks
    periodically, so anything left pending (a restart, a race) is delivered.
    """

    def __init__(
        self,
        *,
        channel: NotificationChannel,
        connect: Callable[[], AbstractContextManager[Connection]],
        poll_seconds: float = 30.0,
    ) -> None:
        self._channel = channel
        self._connect = connect
        self._poll_seconds = poll_seconds
        self._wake = threading.Event()
        self._stopping = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="notifications", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stopping.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def notify(self) -> None:
        self._wake.set()

    def _run(self) -> None:
        while not self._stopping.is_set():
            self._wake.clear()
            try:
                deliver_pending(self._connect, self._channel)
            except Exception:  # Keep delivering through database hiccups.
                logger.exception("Notification worker error")
            self._wake.wait(self._poll_seconds)


_notifier: Notifier = NoNotifier()


def set_notifier(notifier: Notifier) -> None:
    global _notifier
    _notifier = notifier


def get_notifier() -> Notifier:
    return _notifier


NotifierDep = Annotated[Notifier, Depends(get_notifier)]


def commit_and_notify(db: Connection, notifier: Notifier) -> None:
    """Commit the status change first, so delivery can see its notification."""
    db.commit()
    notifier.notify()
