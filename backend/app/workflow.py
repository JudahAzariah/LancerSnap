"""Report status model and permitted transitions (LS-20; US-09, SDD §6.4, RC-03, DD-07).

The backend is the only place a report's status changes, and every change
must be one of the transitions below. Anything else is refused.

| From        | To          | Who                                         |
| :---------- | :---------- | :------------------------------------------ |
| (new)       | Submitted   | the student, by submitting (LS-09)          |
| Submitted   | Assigned    | the system or a reviewer, by routing        |
| Assigned    | In Progress | staff handling the report                   |
| In Progress | Resolved    | staff handling the report                   |
| Resolved    | Closed      | staff handling the report                   |
| Resolved    | Reopened    | the student who submitted it (LS-22)        |
| Reopened    | In Progress | staff handling the report                   |

"Staff handling the report" means staff on its assigned team, or an
administrator (`app.authz.can_manage_report`).

**Closed** (project-owner decision, 2026-11-28, SDD §6.4 open decision):
Closed is a distinct staff action after Resolved. It is final: no transition
leaves Closed, and a student can reopen a report only while it is Resolved.

Reassigning a report to another team (`app.api.workflow`) puts it back to
Assigned for the new team; that is the only other way a status changes.
"""

from typing import Literal

Status = Literal["submitted", "assigned", "in_progress", "resolved", "reopened", "closed"]
Actor = Literal["staff", "student"]

STATUSES: tuple[Status, ...] = (
    "submitted",
    "assigned",
    "in_progress",
    "resolved",
    "reopened",
    "closed",
)

# Changes a person can request. Submitted → Assigned is made by routing only.
TRANSITIONS: dict[Actor, dict[str, frozenset[str]]] = {
    "staff": {
        "assigned": frozenset({"in_progress"}),
        "in_progress": frozenset({"resolved"}),
        "resolved": frozenset({"closed"}),
        "reopened": frozenset({"in_progress"}),
    },
    "student": {
        "resolved": frozenset({"reopened"}),
    },
}

# Statuses in which a report is still being worked, so it can be accepted,
# assigned to a team member, or sent to another team.
ACTIVE_STATUSES: frozenset[str] = frozenset({"assigned", "in_progress", "reopened"})

FINAL_STATUSES: frozenset[str] = frozenset({"closed"})


def is_allowed(actor: Actor, from_status: str, to_status: str) -> bool:
    """Whether this kind of actor may move a report from one status to another."""
    return to_status in TRANSITIONS[actor].get(from_status, frozenset())


def next_statuses(actor: Actor, from_status: str) -> list[str]:
    """The statuses this kind of actor may move a report to, in model order."""
    allowed = TRANSITIONS[actor].get(from_status, frozenset())
    return [status for status in STATUSES if status in allowed]
