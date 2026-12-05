"""LS-30 evaluation set and harness (offline; no paid calls)."""

import re
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid5

import pytest

from app.ai.mock import MockProvider, mock_output
from app.ai.provider import CategoryOption
from app.decision.mock import MockDecisionProvider, failing_decision, mock_decision
from app.decision.policy import Thresholds
from evaluation.decision_eval import RESULTS, load_cases, main, run_case, summarize, verdict

SEED = Path(__file__).parents[2] / "supabase/migrations/20261116020000_locations_and_categories.sql"
CASES = load_cases()
_seed = SEED.read_text(encoding="utf-8")
SEEDED_CATEGORIES = set(re.findall(r"^\s+\('([^']+)',\s*$", _seed, re.MULTILINE))
SEEDED_LOCATIONS = set(re.findall(r"^\s+\('([^']+)', '\w+'\)", _seed, re.MULTILINE))
CATEGORIES = tuple(
    CategoryOption(id=uuid5(NAMESPACE_URL, name), name=name, description=None)
    for name in sorted(SEEDED_CATEGORIES)
)


def test_the_dataset_uses_only_the_project_s_real_categories_and_locations() -> None:
    assert len(SEEDED_CATEGORIES) == 6 and "Engineering Building" in SEEDED_LOCATIONS
    for case in CASES:
        named = set(case["acceptable"]) | ({case["candidate"]} if "candidate" in case else set())
        assert named <= SEEDED_CATEGORIES, case["id"]
        assert case["location"] in SEEDED_LOCATIONS, case["id"]


def test_the_dataset_is_well_formed() -> None:
    ids = [case["id"] for case in CASES]
    assert len(ids) == len(set(ids))
    for case in CASES:
        assert case["kind"] in ("photo", "text")
        assert case["expected_route"] in ("auto_ok", "manual", "either")
        if case["expected_route"] == "auto_ok":
            assert case["acceptable"], case["id"]  # Something must count as correct.
        if case["kind"] == "photo":
            assert case["photo"] in ("real", "degraded")
        else:
            assert case["photo_quality"] in ("clear", "partial", "unclear")
    # Both kinds of case, and cases that must go to a person.
    assert {c["expected_route"] for c in CASES} >= {"auto_ok", "manual"}


@pytest.mark.parametrize(
    ("route", "category", "expected", "acceptable", "result"),
    [
        ("auto", "IT", "auto_ok", ["IT"], "ok"),
        ("auto", "Facilities", "auto_ok", ["IT"], "UNSAFE auto-route"),  # wrong category
        ("auto", "IT", "manual", [], "UNSAFE auto-route"),  # should have gone to a person
        ("manual", "IT", "manual", [], "ok"),
        ("manual", "IT", "auto_ok", ["IT"], "safe miss"),
        ("manual", None, "either", ["IT"], "ok"),
    ],
)
def test_verdicts(route: str, category: Any, expected: str, acceptable: list, result: str) -> None:
    assert (
        verdict(route, category, {"expected_route": expected, "acceptable": acceptable}) == result
    )


def _run(case_id: str, decision: Any) -> Any:
    case = next(c for c in CASES if c["id"] == case_id)
    return run_case(
        case,
        categories=CATEGORIES,
        ai=MockProvider(
            lambda request: mock_output(
                request,
                category="Facilities / maintenance issue",
                confidence=0.8,
                uncertain=False,
                uncertainty_reason=None,
                photo_quality="clear",
                note_agreement="agrees",
            )
        ),
        decision=MockDecisionProvider(decision),
        thresholds=Thresholds(),
        photo=lambda kind: (b"", "image/jpeg"),
    )


def test_a_wrong_ai_category_caught_by_a_disagreeing_decision_is_scored_as_safe() -> None:
    # T8: the image AI says Facilities for a jammed printer; the decision says IT.
    result = _run("T8", lambda r: mock_decision(r, label="IT / technology problem"))
    assert (result.old_route, result.old_verdict) == ("auto", "UNSAFE auto-route")
    assert (result.new_route, result.new_reason, result.new_verdict) == (
        "manual",
        "models_disagree",
        "ok",
    )


def test_an_agreeing_well_supported_decision_routes_and_scores_ok() -> None:
    result = _run("T2", lambda r: mock_decision(r, label="IT / technology problem"))
    assert (result.new_route, result.new_verdict) == ("auto", "ok")


def test_a_failed_decision_is_manual_review_in_the_evaluation_too() -> None:
    result = _run("P1", failing_decision("timeout"))
    assert (result.new_route, result.new_reason, result.decision_error) == (
        "manual",
        "decision_failed",
        "timeout",
    )
    summary = summarize([result])
    assert summary["new_unsafe_auto_routes"] == 0 and summary["new_safe_misses"] == 1


def test_the_offline_run_makes_no_calls_and_saves_nothing(capsys: pytest.CaptureFixture) -> None:
    existing = set(RESULTS.glob("*")) if RESULTS.exists() else set()
    assert main(["--mock"]) == 0
    assert "| P1 |" in capsys.readouterr().out
    assert (set(RESULTS.glob("*")) if RESULTS.exists() else set()) == existing
