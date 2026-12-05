"""Confidence and manual-review policy for bounded decisions (LS-30).

The one place that decides whether a report may be routed automatically.
Thresholds come from settings (`DECISION_*` in backend/.env), not from code
scattered across modules. A report is routed automatically only when every
check passes; anything else goes to manual review with the first failing
reason, so a person decides.

Checks, in order (the multimodal analysis must already be confident, with a
category, before a bounded decision is even requested):

1. `decision_failed`: the provider failed, timed out, or answered outside the
   offered options.
2. `decision_no_category`: it chose "none of these".
3. `models_disagree`: it chose a different category from the analysis.
4. `low_confidence`: its probability for the chosen category is below
   `DECISION_MIN_PROBABILITY`.
5. `insufficient_evidence`: the probability that the photo evidence is
   enough is below `DECISION_MIN_EVIDENCE`.
6. `conflicting_evidence`: there is a note, and the probability that it
   matches the photo evidence is below `DECISION_MIN_CONSISTENCY`.

Passing every check is evidence that the decision is well supported, not a
guarantee that it is correct; staff can always change the category.
"""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from app.decision.provider import Decision

DecisionReason = Literal[
    "decision_failed",
    "decision_no_category",
    "models_disagree",
    "low_confidence",
    "insufficient_evidence",
    "conflicting_evidence",
]

# Defaults; the live values are Settings.decision_min_* (see config.py).
DEFAULT_MIN_PROBABILITY = 0.8
DEFAULT_MIN_EVIDENCE = 0.7
DEFAULT_MIN_CONSISTENCY = 0.5


@dataclass(frozen=True)
class Thresholds:
    min_probability: float = DEFAULT_MIN_PROBABILITY
    min_evidence: float = DEFAULT_MIN_EVIDENCE
    min_consistency: float = DEFAULT_MIN_CONSISTENCY


@dataclass(frozen=True)
class PolicyOutcome:
    auto_route: bool
    # Why it goes to manual review; None when it may be routed.
    reason: DecisionReason | None


def evaluate(
    *,
    analysis_category_id: UUID,
    decision: Decision | None,
    decision_category_id: UUID | None,
    thresholds: Thresholds,
) -> PolicyOutcome:
    """Apply the checks above. `decision` is None when the provider failed."""

    def review(reason: DecisionReason) -> PolicyOutcome:
        return PolicyOutcome(auto_route=False, reason=reason)

    if decision is None:
        return review("decision_failed")
    if decision_category_id is None:
        return review("decision_no_category")
    if decision_category_id != analysis_category_id:
        return review("models_disagree")
    if decision.probability_of_choice() < thresholds.min_probability:
        return review("low_confidence")
    if decision.evidence_sufficient < thresholds.min_evidence:
        return review("insufficient_evidence")
    if (
        decision.evidence_consistent is not None
        and decision.evidence_consistent < thresholds.min_consistency
    ):
        return review("conflicting_evidence")
    return PolicyOutcome(auto_route=True, reason=None)
