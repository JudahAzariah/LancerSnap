"""Bounded decision interface (LS-30).

A bounded decision provider chooses among **predefined options**. It never
writes descriptions, never names a team or a person, and never sees the photo
or who submitted the report. It receives only the normalized evidence that the
multimodal AI analysis extracted (what the photo visibly shows and how clear
it is), the student's optional note, the campus location name, and the active
categories with their administrator-written descriptions.

Everything outside `app/decision/` talks to it only through `DecisionProvider`,
so the provider can be replaced (for example another typed-decision service)
by adding a class with the same `decide` method. Only `jev.py` imports the
TypeSafe SDK.

Its answer is validated here, by the backend, before anything uses it: the
chosen option must be one that was offered, and every probability must be a
real number from 0 to 1. A provider's output is decision evidence, not a
guarantee of correctness; the policy (`policy.py`) decides what to do with it.
"""

import math
from dataclasses import dataclass
from typing import Protocol

from app.ai.provider import CategoryOption

# The option offered alongside the categories for "nothing fits".
NONE_OF_THESE = "None of these categories"
# Probabilities from a provider must sum to 1 within this tolerance.
PROBABILITY_SUM_TOLERANCE = 0.02


@dataclass(frozen=True)
class DecisionRequest:
    """The only report content sent to a bounded decision provider (text only)."""

    visible_evidence: tuple[str, ...]
    photo_quality: str
    note: str | None
    location_name: str
    categories: tuple[CategoryOption, ...]

    def option_labels(self) -> tuple[str, ...]:
        """The options offered: every active category name, then "none of these"."""
        return (*(option.name for option in self.categories), none_label(self.categories))


@dataclass(frozen=True)
class Decision:
    """A provider's raw answer, kept whole for the audit record."""

    # Exactly one of the offered option labels.
    chosen_label: str
    # Probability of every offered option, summing to 1.
    probabilities: dict[str, float]
    # The provider's own confidence in the choice (0 to 1).
    confidence: float
    # Probability that the evidence is enough to identify the issue.
    evidence_sufficient: float
    # Probability that the photo evidence and the note describe the same issue;
    # None when there is no note to compare.
    evidence_consistent: float | None
    model: str | None = None
    request_id: str | None = None

    def probability_of_choice(self) -> float:
        return self.probabilities.get(self.chosen_label, 0.0)


class DecisionProviderError(Exception):
    """A bounded decision failed. `code` is short, non-sensitive, and safe to store."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class DecisionProvider(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def model(self) -> str: ...

    def decide(self, request: DecisionRequest) -> Decision:
        """One bounded decision. Raises DecisionProviderError on any failure."""
        ...


def none_label(categories: tuple[CategoryOption, ...]) -> str:
    """The "none of these" label, kept distinct from every category name."""
    names = {option.name for option in categories}
    label = NONE_OF_THESE
    while label in names:
        label += " (option)"
    return label


def _probability(value: object) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
        and 0.0 <= value <= 1.0
    )


def validate_decision(decision: Decision, request: DecisionRequest) -> Decision:
    """Reject any answer that is not strictly within the offered options.

    Done here, outside any provider, so no provider can introduce a category,
    team, or value that the application did not offer.
    """
    offered = request.option_labels()
    if decision.chosen_label not in offered:
        raise DecisionProviderError("invalid_category")
    if not decision.probabilities or not set(decision.probabilities) <= set(offered):
        raise DecisionProviderError("invalid_response")
    if not all(_probability(value) for value in decision.probabilities.values()):
        raise DecisionProviderError("invalid_response")
    if abs(sum(decision.probabilities.values()) - 1.0) > PROBABILITY_SUM_TOLERANCE:
        raise DecisionProviderError("invalid_response")
    for value in (decision.confidence, decision.evidence_sufficient):
        if not _probability(value):
            raise DecisionProviderError("invalid_response")
    if decision.evidence_consistent is not None and not _probability(decision.evidence_consistent):
        raise DecisionProviderError("invalid_response")
    if request.note and decision.evidence_consistent is None:
        raise DecisionProviderError("invalid_response")  # The note was not weighed.
    return decision
