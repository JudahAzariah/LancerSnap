"""Bounded decision layer (LS-30). See `provider.py` for the interface and `policy.py`."""

from app.config import Settings
from app.decision.policy import Thresholds
from app.decision.provider import DecisionProvider
from app.decision.service import DecisionRunner

__all__ = ["DecisionNotConfigured", "get_decision_runner"]


class DecisionNotConfigured(Exception):
    """Bounded decisions are turned on, but the provider is missing its settings."""


def thresholds_from(settings: Settings) -> Thresholds:
    return Thresholds(
        min_probability=settings.decision_min_probability,
        min_evidence=settings.decision_min_evidence,
        min_consistency=settings.decision_min_consistency,
    )


def get_decision_runner(settings: Settings) -> DecisionRunner | None:
    """The configured provider, or None when bounded decisions are turned off.

    Turned off means no report is routed automatically: every analyzed report
    goes to manual review (`decision_unavailable`), by the owner's decision.
    """
    choice = settings.decision_provider.strip().lower()
    if choice in ("", "disabled"):
        return None
    provider: DecisionProvider
    if choice == "mock":
        from app.decision.mock import MockDecisionProvider

        provider = MockDecisionProvider()
    elif choice == "jev":
        if not settings.typesafe_api_key:
            raise DecisionNotConfigured("DECISION_PROVIDER=jev needs TYPESAFE_API_KEY")
        from app.decision.jev import JevProvider

        provider = JevProvider(
            api_key=settings.typesafe_api_key,
            model=settings.decision_model,
            timeout_seconds=settings.decision_timeout_seconds,
        )
    else:
        raise DecisionNotConfigured(f"Unknown DECISION_PROVIDER: {settings.decision_provider!r}")
    return DecisionRunner(provider=provider, thresholds=thresholds_from(settings))
