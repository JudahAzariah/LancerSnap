"""Run and record a bounded decision for a validated analysis (LS-30).

Called by the analysis worker after a successful, confident analysis. It
never changes the report: it writes one audit row to `ai_decisions` with the
raw decision evidence and the policy outcome. Routing (`app/routing.py`)
reads that row; a missing row means "no bounded decision" and the report goes
to manual review.

A failure of any kind is recorded as a failed decision (manual review). It is
never retried silently into an automatic route, and it never affects the
saved report or the analysis.
"""

import logging
from dataclasses import dataclass
from uuid import UUID

from psycopg.types.json import Jsonb

from app.ai.provider import AnalysisOutput, CategoryOption
from app.db import Connection
from app.decision.policy import PolicyOutcome, Thresholds, evaluate
from app.decision.provider import (
    Decision,
    DecisionProvider,
    DecisionProviderError,
    DecisionRequest,
    validate_decision,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class DecisionRunner:
    provider: DecisionProvider
    thresholds: Thresholds = Thresholds()


def build_request(
    output: AnalysisOutput,
    *,
    note: str | None,
    location_name: str,
    categories: tuple[CategoryOption, ...],
) -> DecisionRequest:
    # Normalized evidence only: never the AI-written summary or details, never
    # the photo, never who submitted it (see app/decision/provider.py).
    return DecisionRequest(
        visible_evidence=tuple(output.visible_evidence),
        photo_quality=output.photo_quality,
        note=note.strip() if note and note.strip() else None,
        location_name=location_name,
        categories=categories,
    )


def run_decision(
    db: Connection,
    runner: DecisionRunner,
    *,
    report_id: UUID,
    analysis_id: UUID,
    analysis_category_id: UUID,
    request: DecisionRequest,
) -> PolicyOutcome:
    """Ask the provider, apply the policy, and record both. Part of the caller's transaction."""
    decision: Decision | None = None
    error_code: str | None = None
    try:
        decision = validate_decision(runner.provider.decide(request), request)
    except DecisionProviderError as error:
        error_code = error.code
    except Exception:  # A bug must not route a report; it goes to a person.
        logger.exception("Bounded decision failed unexpectedly for report %s", report_id)
        error_code = "error"
    if error_code is not None:
        logger.warning("Bounded decision for report %s failed: %s", report_id, error_code)

    chosen_category_id = None
    if decision is not None:
        by_name = {option.name: option.id for option in request.categories}
        chosen_category_id = by_name.get(decision.chosen_label)
    outcome = evaluate(
        analysis_category_id=analysis_category_id,
        decision=decision,
        decision_category_id=chosen_category_id,
        thresholds=runner.thresholds,
    )
    db.execute(
        """
        insert into public.ai_decisions (
            report_id, analysis_id, processing_status, error_message, provider, model,
            request_id, chosen_label, chosen_category_id, probabilities, confidence,
            evidence_sufficient, evidence_consistent, outcome, outcome_reason)
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (
            report_id,
            analysis_id,
            "failed" if decision is None else "succeeded",
            error_code,
            runner.provider.name,
            (decision.model if decision and decision.model else runner.provider.model),
            decision.request_id if decision else None,
            decision.chosen_label if decision else None,
            chosen_category_id,
            Jsonb(_rounded(decision.probabilities)) if decision else None,
            round(decision.confidence, 3) if decision else None,
            round(decision.evidence_sufficient, 3) if decision else None,
            (
                round(decision.evidence_consistent, 3)
                if decision and decision.evidence_consistent is not None
                else None
            ),
            "auto_route" if outcome.auto_route else "manual_review",
            outcome.reason,
        ),
    )
    return outcome


def _rounded(probabilities: dict[str, float]) -> dict[str, float]:
    return {label: round(value, 4) for label, value in probabilities.items()}
