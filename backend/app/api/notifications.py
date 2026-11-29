"""The signed-in user's in-app notifications (LS-21; US-04, RC-12, RC-01).

* `GET  /notifications/mine`: delivered notifications, newest first, each
  describing one status change on one of the caller's own reports;
* `GET  /notifications/unread-count`: how many of those are unread;
* `POST /notifications/{id}/read`: mark one as read;
* `POST /notifications/read-all`: mark all as read.

Only notifications addressed to the caller are ever returned or changed;
anyone else's get the same 404 as one that does not exist. A notification
whose delivery failed is not shown, but the status it was about is still in
the report's details: the report record is what counts (SDD §5.7).
Notifications never say who made a change or which team has the report.
"""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.authz import CurrentProfile
from app.db import Db

router = APIRouter(prefix="/notifications", tags=["notifications"])


class Notification(BaseModel):
    id: UUID
    report_id: UUID
    reference_code: str
    to_status: str
    # The staff member's note to the student, if they wrote one.
    note: str | None
    created_at: datetime
    read: bool


class UnreadCount(BaseModel):
    count: int


_VISIBLE = """
    from public.notifications n
    join public.status_history h on h.id = n.status_history_id
    join public.reports r on r.id = n.report_id
    where n.recipient_id = %(me)s and n.channel = 'in_app' and n.delivery_state = 'sent'
"""


@router.get("/mine")
def my_notifications(profile: CurrentProfile, db: Db) -> list[Notification]:
    rows = db.execute(
        f"""
        select n.id, n.report_id, r.reference_code, h.to_status::text as to_status, h.note,
               n.created_at, n.read_at is not null as read
        {_VISIBLE}
        order by n.created_at desc, n.id desc
        limit 100
        """,
        {"me": profile.id},
    ).fetchall()
    return [Notification(**row) for row in rows]


@router.get("/unread-count")
def unread_count(profile: CurrentProfile, db: Db) -> UnreadCount:
    row = db.execute(
        f"select count(*) as count {_VISIBLE} and n.read_at is null", {"me": profile.id}
    ).fetchone()
    return UnreadCount(count=row["count"] if row else 0)


@router.post("/read-all")
def mark_all_read(profile: CurrentProfile, db: Db) -> UnreadCount:
    db.execute(
        """
        update public.notifications set read_at = now()
        where recipient_id = %s and read_at is null
        """,
        (profile.id,),
    )
    return UnreadCount(count=0)


@router.post("/{notification_id}/read")
def mark_read(notification_id: UUID, profile: CurrentProfile, db: Db) -> dict[str, bool]:
    row = db.execute(
        """
        update public.notifications set read_at = coalesce(read_at, now())
        where id = %s and recipient_id = %s
        returning id
        """,
        (notification_id, profile.id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    return {"read": True}
