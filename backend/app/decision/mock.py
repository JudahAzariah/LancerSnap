"""Mock bounded decision provider for development and tests. No network calls, no cost."""

from collections.abc import Callable

from app.decision.provider import Decision, DecisionProviderError, DecisionRequest


class MockDecisionProvider:
    """By default it picks the first offered category with certainty.

    `behavior` lets tests script each answer or raise DecisionProviderError.
    """

    def __init__(self, behavior: Callable[[DecisionRequest], Decision] | None = None) -> None:
        self._behavior = behavior
        self.requests: list[DecisionRequest] = []

    @property
    def name(self) -> str:
        return "mock"

    @property
    def model(self) -> str:
        return "mock"

    def decide(self, request: DecisionRequest) -> Decision:
        self.requests.append(request)
        if self._behavior is not None:
            return self._behavior(request)
        return mock_decision(request)


def mock_decision(
    request: DecisionRequest,
    *,
    label: str | None = None,
    probability: float = 1.0,
    evidence_sufficient: float = 1.0,
    evidence_consistent: float | None = 1.0,
) -> Decision:
    """A valid decision for `label` (default: the first offered option)."""
    options = request.option_labels()
    chosen = label if label is not None else options[0]
    rest = [option for option in options if option != chosen]
    share = (1.0 - probability) / len(rest) if rest else 0.0
    probabilities = {option: share for option in rest} | {chosen: probability}
    return Decision(
        chosen_label=chosen,
        probabilities=probabilities,
        confidence=probability,
        evidence_sufficient=evidence_sufficient,
        evidence_consistent=evidence_consistent if request.note else None,
        model="mock",
        request_id=None,
    )


def failing_decision(code: str) -> Callable[[DecisionRequest], Decision]:
    def behavior(_: DecisionRequest) -> Decision:
        raise DecisionProviderError(code)

    return behavior
