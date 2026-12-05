"""A report's AI analysis, for staff review (LS-11; US-08, RC-01, RC-03, DD-08).

* `GET  /reports/{id}/analysis` returns the current (newest) analysis attempt,
  including whether it is still pending or failed.
* `POST /reports/{id}/analysis` sends the report for analysis again, for
  example after a failure. Each request is a new attempt; earlier ones are kept.

Only staff on the report's assigned team and administrators can use these.
Anyone else gets the same 404 as for a report that does not exist. The result
is advisory: nothing here changes the report.
"""

from datetime import datetime
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.analysis import Queue, queue_analysis
from app.authz import Profile, StaffProfile, can_manage_report
from app.db import Db

router = APIRouter(prefix="/reports", tags=["analysis"])


class SuggestedCategory(BaseModel):
    id: UUID
    name: str


class BoundedDecision(BaseModel):
    """The bounded decision made on this analysis (LS-30), for staff and audit.

    It is a choice among the offered categories plus raw probabilities, never
    a description. Field meanings are in docs/AI-Analysis-Schema.md.
    """

    processing_status: str  # succeeded | failed
    error: str | None
    provider: str
    model: str | None
    request_id: str | None
    # The chosen option, exactly as offered (a category name or "none of these").
    chosen_label: str | None
    chosen_category: SuggestedCategory | None
    # Probability of the chosen option, and of every offered option.
    probability: float | None
    probabilities: dict[str, float] | None
    evidence_sufficient: float | None
    evidence_consistent: float | None
    # What the policy concluded: auto_route | manual_review, and why.
    outcome: str
    outcome_reason: str | None
    created_at: datetime


class Analysis(BaseModel):
    """One analysis attempt. Suggestion fields are filled only when it succeeded.

    Field meanings are documented in docs/AI-Analysis-Schema.md.
    """

    id: UUID
    processing_status: str  # pending | succeeded | failed
    category: SuggestedCategory | None
    summary: str | None
    details: list[str] | None
    # LS-30 evidence: what the photo visibly shows, kept apart from the summary.
    visible_evidence: list[str] | None
    photo_quality: str | None  # clear | partial | unclear
    note_agreement: str | None  # agrees | no_note | unclear | conflicts
    priority: str | None  # low | medium | high
    potential_safety_hazard: bool | None
    confidence: float | None
    uncertain: bool
    uncertainty_reason: str | None
    # Short failure reason (for example "timeout"); null unless failed.
    error: str | None
    provider: str | None
    model: str | None
    created_at: datetime
    completed_at: datetime | None
    # Null when none was made (turned off, analysis failed or was uncertain).
    decision: BoundedDecision | None = None


_SELECT = """
    select a.id, a.processing_status::text as processing_status,
           c.id as category_id, c.name as category_name,
           a.summary, a.details, a.visible_evidence, a.photo_quality, a.note_agreement,
           a.suggested_priority::text as priority,
           a.is_potential_safety_hazard as potential_safety_hazard,
           a.confidence::float8 as confidence, a.is_uncertain as uncertain,
           a.uncertainty_reason, a.error_message as error,
           a.provider, a.model, a.created_at, a.completed_at
    from public.ai_analyses a
    left join public.categories c on c.id = a.suggested_category_id
"""


def _analysis(row: dict[str, object]) -> Analysis:
    category_id, category_name = row.pop("category_id"), row.pop("category_name")
    category = (
        SuggestedCategory(id=category_id, name=category_name) if category_id is not None else None
    )
    return Analysis(category=category, **row)


def _decision(db: Db, analysis_id: UUID) -> BoundedDecision | None:
    row = db.execute(
        """
        select d.processing_status, d.error_message as error, d.provider, d.model,
               d.request_id, d.chosen_label, c.id as category_id, c.name as category_name,
               d.probabilities, d.evidence_sufficient::float8 as evidence_sufficient,
               d.evidence_consistent::float8 as evidence_consistent,
               d.outcome, d.outcome_reason, d.created_at
        from public.ai_decisions d
        left join public.categories c on c.id = d.chosen_category_id
        where d.analysis_id = %s order by d.created_at desc, d.id desc limit 1
        """,
        (analysis_id,),
    ).fetchone()
    if row is None:
        return None
    category_id, category_name = row.pop("category_id"), row.pop("category_name")
    probabilities = row["probabilities"]
    return BoundedDecision(
        chosen_category=(
            SuggestedCategory(id=category_id, name=category_name) if category_id else None
        ),
        probability=(
            probabilities.get(row["chosen_label"])
            if probabilities and row["chosen_label"]
            else None
        ),
        **row,
    )


def _require_manageable_report(
    db: Db, report_id: UUID, profile: Profile, *, lock: bool = False
) -> None:
    # Locking the report serializes concurrent "analyze again" requests, so
    # only one pending analysis can be queued at a time.
    row = db.execute(
        "select assigned_team_id from public.reports where id = %s"
        + (" for update" if lock else ""),
        (report_id,),
    ).fetchone()
    if row is None or not can_manage_report(profile, assigned_team_id=row["assigned_team_id"]):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report not found")


@router.get("/{report_id}/analysis")
def get_analysis(report_id: UUID, profile: StaffProfile, db: Db) -> Analysis:
    _require_manageable_report(db, report_id, profile)
    row = db.execute(
        f"{_SELECT} where a.report_id = %s order by a.created_at desc, a.id desc limit 1",
        (report_id,),
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="This report has not been analyzed"
        )
    analysis = _analysis(row)
    analysis.decision = _decision(db, analysis.id)
    return analysis


@router.post("/{report_id}/analysis", status_code=status.HTTP_202_ACCEPTED)
def request_analysis(
    report_id: UUID,
    profile: StaffProfile,
    db: Db,
    analysis_queue: Queue,
) -> Analysis:
    _require_manageable_report(db, report_id, profile, lock=True)
    if not analysis_queue.enabled:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="AI analysis is not available. The report can still be reviewed by staff.",
        )
    pending = db.execute(
        """
        select 1 from public.ai_analyses
        where report_id = %s and processing_status = 'pending' limit 1
        """,
        (report_id,),
    ).fetchone()
    if pending is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This report is already waiting for analysis.",
        )
    analysis_id = queue_analysis(db, report_id)
    row = db.execute(f"{_SELECT} where a.id = %s", (analysis_id,)).fetchone()
    assert row is not None
    # Commit before waking the worker, so it can see the new analysis.
    db.commit()
    analysis_queue.notify()
    return _analysis(row)
