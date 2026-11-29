"""Report assignment and status updates (LS-20; US-09, US-03, RC-01, RC-03, RC-12,
DD-07, RISK-02, SDD §2.2, §5.3, §6.4).

Staff handling a report (its team, or administrators) can:

* `GET  /reports/{id}/workflow`: see its status, team, assignee, the status
  changes they may make next, the team members it can be assigned to, and
  the assignment history;
* `POST /reports/{id}/status`: change its status, only along the permitted
  transitions in `app.workflow`, with an optional note **the student sees**;
* `PUT  /reports/{id}/assignee`: accept it (assign it to themselves), assign
  it to another staff member on its team, or release it (`user_id: null`);
* `PUT  /reports/{id}/team`: send it to another team when its current team
  is not the right one. It goes back to Assigned for that team.

Every change records who made it and when: status changes in
`status_history` (shown to the student, without the actor), team and
assignee changes in `assignment_history` (staff only, so the student is never
told which team or person has the report).

Anyone else gets the same 404 as for a report that does not exist. A report
still waiting in manual review must be sent to a team from Manual review
(LS-17) first. Refused changes leave the report unchanged.
"""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, StringConstraints

from app.authz import Profile, StaffProfile, can_manage_report
from app.db import Connection, Db
from app.notifications import NotifierDep, commit_and_notify, record_status_change
from app.workflow import ACTIVE_STATUSES, Status, is_allowed, next_statuses

router = APIRouter(prefix="/reports", tags=["workflow"])

MAX_NOTE_LENGTH = 500
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_NOTE_LENGTH)]

IN_REVIEW = "This report is waiting in manual review. Send it to a team from Manual review first."
NOT_ACTIVE = "This report is no longer being worked on, so who handles it cannot change."


class Person(BaseModel):
    id: UUID
    name: str


class TeamRef(BaseModel):
    id: UUID
    name: str


class AssignmentChange(BaseModel):
    from_team: str | None
    to_team: str | None
    from_assignee: str | None
    to_assignee: str | None
    actor: str | None  # None: made by the system
    note: str | None
    created_at: datetime


class StudentUpdate(BaseModel):
    to_status: str
    channel: str
    delivery_state: str  # pending | sent | failed
    failure_reason: str | None
    created_at: datetime
    attempted_at: datetime | None


class WorkflowView(BaseModel):
    status: str
    team: TeamRef | None
    assignee: Person | None
    in_manual_review: bool
    # The statuses the caller may move the report to now.
    next_statuses: list[str]
    # Whether it can be accepted, assigned, or sent to another team now.
    can_change_assignment: bool
    # Staff on the report's team, who it can be assigned to.
    team_members: list[Person]
    # Oldest first.
    history: list[AssignmentChange]
    # Notifications sent to the student about this report, oldest first (LS-21).
    student_updates: list[StudentUpdate]


class StatusUpdate(BaseModel):
    status: Status
    note: Note | None = None


class AssigneeUpdate(BaseModel):
    user_id: UUID | None


class TeamUpdate(BaseModel):
    team_id: UUID
    note: Note | None = None


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")


def _conflict(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_409_CONFLICT, detail=detail)


def _invalid(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


def _load(db: Connection, report_id: UUID, profile: Profile, *, lock: bool) -> dict[str, object]:
    report = db.execute(
        f"""
        select id, status::text as status, assigned_team_id, assigned_to, review_reason
        from public.reports where id = %s {"for update" if lock else ""}
        """,
        (report_id,),
    ).fetchone()
    if report is None or not can_manage_report(
        profile, assigned_team_id=report["assigned_team_id"]
    ):
        raise _not_found()
    return report


def _name(profile: str, user: str) -> str:
    """SQL for a person's display name, falling back to their email."""
    return f"coalesce(nullif(trim({profile}.display_name), ''), {user}.email, 'Unknown user')"


_PERSON_NAME = _name("p", "u")


def _team_members(db: Connection, team_id: object) -> list[Person]:
    if team_id is None:
        return []
    rows = db.execute(
        f"""
        select p.id, {_PERSON_NAME} as name
        from public.team_members tm
        join public.profiles p on p.id = tm.user_id and p.role = 'staff'
        left join auth.users u on u.id = p.id
        where tm.team_id = %s
        order by name, p.id
        """,
        (team_id,),
    ).fetchall()
    return [Person(**row) for row in rows]


def _student_updates(db: Connection, report_id: UUID) -> list[dict[str, object]]:
    return db.execute(
        """
        select h.to_status::text as to_status, n.channel, n.delivery_state::text as delivery_state,
               n.failure_reason, n.created_at, n.attempted_at
        from public.notifications n
        join public.status_history h on h.id = n.status_history_id
        where n.report_id = %s
        order by n.created_at, n.id
        """,
        (report_id,),
    ).fetchall()


def _view(db: Connection, report_id: UUID, profile: Profile) -> WorkflowView:
    report = _load(db, report_id, profile, lock=False)
    in_review = report["review_reason"] is not None
    team = db.execute(
        "select id, name from public.teams where id = %s", (report["assigned_team_id"],)
    ).fetchone()
    assignee = db.execute(
        f"""
        select p.id, {_PERSON_NAME} as name
        from public.profiles p left join auth.users u on u.id = p.id
        where p.id = %s
        """,
        (report["assigned_to"],),
    ).fetchone()
    history = db.execute(
        f"""
        select ft.name as from_team, tt.name as to_team,
               {_name("fa", "fau")} as from_assignee,
               {_name("ta", "tau")} as to_assignee,
               {_name("ac", "acu")} as actor,
               h.from_assignee_id, h.to_assignee_id, h.actor_id, h.note, h.created_at
        from public.assignment_history h
        left join public.teams ft on ft.id = h.from_team_id
        left join public.teams tt on tt.id = h.to_team_id
        left join public.profiles fa on fa.id = h.from_assignee_id
        left join auth.users fau on fau.id = h.from_assignee_id
        left join public.profiles ta on ta.id = h.to_assignee_id
        left join auth.users tau on tau.id = h.to_assignee_id
        left join public.profiles ac on ac.id = h.actor_id
        left join auth.users acu on acu.id = h.actor_id
        where h.report_id = %s
        order by h.created_at, h.id
        """,
        (report_id,),
    ).fetchall()
    return WorkflowView(
        status=str(report["status"]),
        team=TeamRef(**team) if team else None,
        assignee=Person(**assignee) if assignee else None,
        in_manual_review=in_review,
        next_statuses=[] if in_review else next_statuses("staff", str(report["status"])),
        can_change_assignment=not in_review and report["status"] in ACTIVE_STATUSES,
        team_members=_team_members(db, report["assigned_team_id"]),
        student_updates=[StudentUpdate(**row) for row in _student_updates(db, report_id)],
        history=[
            AssignmentChange(
                from_team=row["from_team"],
                to_team=row["to_team"],
                # A null id means "nobody", not an unknown person.
                from_assignee=row["from_assignee"] if row["from_assignee_id"] else None,
                to_assignee=row["to_assignee"] if row["to_assignee_id"] else None,
                actor=row["actor"] if row["actor_id"] else None,
                note=row["note"],
                created_at=row["created_at"],
            )
            for row in history
        ],
    )


def _record_assignment(
    db: Connection,
    report: dict[str, object],
    *,
    to_team: object,
    to_assignee: object,
    actor: UUID,
    note: str | None,
) -> None:
    db.execute(
        """
        insert into public.assignment_history
          (report_id, from_team_id, to_team_id, from_assignee_id, to_assignee_id, actor_id, note)
        values (%s, %s, %s, %s, %s, %s, %s)
        """,
        (
            report["id"],
            report["assigned_team_id"],
            to_team,
            report["assigned_to"],
            to_assignee,
            actor,
            note,
        ),
    )


def _record_status(
    db: Connection, report: dict[str, object], to_status: str, actor: UUID, note: str | None
) -> None:
    # Also queues the student's notification (LS-21).
    record_status_change(
        db,
        report["id"],
        from_status=report["status"],
        to_status=to_status,
        actor_id=actor,
        note=note,
    )


def _require_active(report: dict[str, object]) -> None:
    if report["review_reason"] is not None:
        raise _conflict(IN_REVIEW)
    if report["status"] not in ACTIVE_STATUSES:
        raise _conflict(NOT_ACTIVE)


@router.get("/{report_id}/workflow")
def get_workflow(report_id: UUID, profile: StaffProfile, db: Db) -> WorkflowView:
    return _view(db, report_id, profile)


@router.post("/{report_id}/status")
def update_status(
    report_id: UUID, body: StatusUpdate, profile: StaffProfile, db: Db, notifier: NotifierDep
) -> WorkflowView:
    report = _load(db, report_id, profile, lock=True)
    if report["review_reason"] is not None:
        raise _conflict(IN_REVIEW)
    if not is_allowed("staff", str(report["status"]), body.status):
        raise _conflict("That status change is not allowed for this report right now.")
    if body.status == "resolved" and not body.note:
        # The student is told how it was resolved (US-10, LS-22).
        raise _invalid("Add a resolution note for the student.")

    db.execute(
        "update public.reports set status = %s::public.report_status where id = %s",
        (body.status, report_id),
    )
    _record_status(db, report, body.status, profile.id, body.note or None)
    commit_and_notify(db, notifier)
    return _view(db, report_id, profile)


@router.put("/{report_id}/assignee")
def update_assignee(
    report_id: UUID, body: AssigneeUpdate, profile: StaffProfile, db: Db
) -> WorkflowView:
    report = _load(db, report_id, profile, lock=True)
    _require_active(report)
    if body.user_id is not None and body.user_id not in {
        member.id for member in _team_members(db, report["assigned_team_id"])
    }:
        raise _invalid("Choose a staff member on this report's team.")

    if body.user_id != report["assigned_to"]:
        db.execute(
            "update public.reports set assigned_to = %s where id = %s", (body.user_id, report_id)
        )
        _record_assignment(
            db,
            report,
            to_team=report["assigned_team_id"],
            to_assignee=body.user_id,
            actor=profile.id,
            note=None,
        )
    return _view(db, report_id, profile)


@router.put("/{report_id}/team")
def update_team(
    report_id: UUID, body: TeamUpdate, profile: StaffProfile, db: Db, notifier: NotifierDep
) -> dict[str, str]:
    """Send the report to another team. The caller may lose access to it."""
    report = _load(db, report_id, profile, lock=True)
    _require_active(report)
    team = db.execute(
        "select is_manual_review from public.teams where id = %s and is_active", (body.team_id,)
    ).fetchone()
    if team is None:
        raise _invalid("Choose an active team.")
    if team["is_manual_review"]:
        raise _invalid("Choose the team that should handle the report, not manual review.")
    if body.team_id == report["assigned_team_id"]:
        raise _invalid("The report is already with that team.")

    db.execute(
        """
        update public.reports
        set assigned_team_id = %s, assigned_to = null, status = 'assigned'
        where id = %s
        """,
        (body.team_id, report_id),
    )
    _record_assignment(
        db, report, to_team=body.team_id, to_assignee=None, actor=profile.id, note=body.note or None
    )
    if report["status"] != "assigned":
        # The student sees that it is assigned again, not which team has it.
        _record_status(db, report, "assigned", profile.id, None)
        commit_and_notify(db, notifier)
    return {"status": "assigned"}
