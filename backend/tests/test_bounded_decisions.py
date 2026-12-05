"""Bounded decision layer (LS-30): Jev adapter, policy, routing, and human override.

Every provider here is a mock or a fake SDK response: the suite makes no paid
calls. Each test name says which required scenario it covers.
"""

import math
from types import SimpleNamespace
from typing import Any
from uuid import UUID

import psycopg
import pytest
import typesafe_sdk as ts
from fastapi.testclient import TestClient

from app.ai.mock import MockProvider, always_fail, mock_output
from app.ai.provider import CategoryOption
from app.config import Settings
from app.decision import DecisionNotConfigured, get_decision_runner
from app.decision.jev import JevProvider
from app.decision.mock import MockDecisionProvider, failing_decision, mock_decision
from app.decision.policy import Thresholds, evaluate
from app.decision.provider import (
    NONE_OF_THESE,
    Decision,
    DecisionProviderError,
    DecisionRequest,
    none_label,
    validate_decision,
)
from app.decision.service import DecisionRunner
from tests.conftest import FakeStorage, add_member, auth_as, create_team, create_user
from tests.test_analysis import analyses, run_once, submit
from tests.test_analysis_schema import add_category
from tests.test_routing import add_rule, report_row

Db = psycopg.Connection[Any]

FACILITIES = CategoryOption(id=UUID(int=1), name="Facilities", description="Broken things")
IT = CategoryOption(id=UUID(int=2), name="IT", description="Technology problems")
REQUEST = DecisionRequest(
    visible_evidence=("A floor outlet cover appears open",),
    photo_quality="clear",
    note="Broken charger point",
    location_name="Engineering Building",
    categories=(FACILITIES, IT),
)


def confident_ai(category: str = "Facilities", **overrides: Any) -> MockProvider:
    values: dict[str, Any] = {
        "category": category,
        "confidence": 0.9,
        "uncertain": False,
        "uncertainty_reason": None,
        "photo_quality": "clear",
        "note_agreement": "agrees",
    } | overrides
    return MockProvider(lambda request: mock_output(request, **values))


def runner(behavior: Any = None, **thresholds: float) -> DecisionRunner:
    return DecisionRunner(
        provider=MockDecisionProvider(behavior), thresholds=Thresholds(**thresholds)
    )


def deciding(label: str | None, **values: Any) -> Any:
    return lambda request: mock_decision(request, label=label, **values)


@pytest.fixture
def world(db: Db) -> dict[str, Any]:
    """Two categories, a Facilities rule, and a review team with a reviewer."""
    facilities, it = add_category(db, "Facilities"), add_category(db, "IT")
    facilities_team, it_team = create_team(db, "Facilities team"), create_team(db, "IT team")
    review_team = create_team(db, "Review team")
    db.execute("update public.teams set is_manual_review = true where id = %s", (review_team,))
    add_rule(db, facilities, facilities_team)
    reviewer = create_user(db, "staff")
    add_member(db, review_team, reviewer)
    return {
        "facilities": facilities,
        "it": it,
        "facilities_team": facilities_team,
        "it_team": it_team,
        "review_team": review_team,
        "reviewer": reviewer,
    }


def state(db: Db, report_id: str) -> tuple[Any, str | None]:
    row = db.execute(
        "select assigned_team_id, review_reason from public.reports where id = %s", (report_id,)
    ).fetchone()
    return row["assigned_team_id"], row["review_reason"]


def decisions(db: Db, report_id: str) -> list[dict[str, Any]]:
    return db.execute(
        "select * from public.ai_decisions where report_id = %s order by created_at, id",
        (report_id,),
    ).fetchall()


# --- 1. A valid Jev decision (adapter, fake SDK response) ------------------------------


def fake_response(
    choice: str = "Facilities",
    probabilities: dict[str, float] | None = None,
    sufficient: float = 0.95,
    consistent: float | None = 0.9,
) -> Any:
    probabilities = probabilities or {"Facilities": 0.9, "IT": 0.08, NONE_OF_THESE: 0.02}
    nouls = {"evidence_sufficient": SimpleNamespace(noul=sufficient)}
    if consistent is not None:
        nouls["evidence_consistent"] = SimpleNamespace(noul=consistent)
    return SimpleNamespace(
        choices={
            "category": SimpleNamespace(choice=choice, probabilities=probabilities, confidence=0.85)
        },
        nouls=nouls,
        model="jev-1.14.0",
        request_id="req_123",
    )


def jev() -> JevProvider:
    return JevProvider(api_key="test-key", model="jev-1.14.0", timeout_seconds=5)


def test_1_a_valid_jev_decision_is_read_with_its_raw_evidence() -> None:
    decision = jev().interpret(fake_response(), REQUEST)
    assert decision.chosen_label == "Facilities"
    assert decision.probability_of_choice() == 0.9
    assert (decision.evidence_sufficient, decision.evidence_consistent) == (0.95, 0.9)
    assert (decision.model, decision.request_id) == ("jev-1.14.0", "req_123")


def test_jev_is_asked_only_bounded_questions_about_text_evidence() -> None:
    provider = jev()
    questions = provider.build_questions(REQUEST)
    category = questions["category"]
    assert isinstance(category, ts.Choice)
    # The options are exactly the active categories plus "none of these".
    assert list(category.criteria) == ["Facilities", "IT", NONE_OF_THESE]
    assert category.criteria["Facilities"] == "Broken things"
    assert isinstance(questions["evidence_sufficient"], ts.Noul)
    assert isinstance(questions["evidence_consistent"], ts.Noul)
    # Without a note there is nothing to compare, so that question is not asked.
    no_note = DecisionRequest(**{**REQUEST.__dict__, "note": None})
    assert "evidence_consistent" not in provider.build_questions(no_note)


def test_jev_receives_text_evidence_only_never_the_summary_photo_or_identity() -> None:
    state_sent = JevProvider.build_state(REQUEST)
    assert set(state_sent) == {"photo_evidence", "photo_quality", "student_note", "campus_location"}
    text = str(state_sent)
    for forbidden in ("summary", "submitter", "email", "image", "base64"):
        assert forbidden not in text


def test_the_none_option_never_collides_with_a_category_name() -> None:
    clash = CategoryOption(id=UUID(int=3), name=NONE_OF_THESE, description=None)
    assert none_label((FACILITIES, clash)) not in {FACILITIES.name, clash.name}


# --- 2. An invalid category, and 7. malformed responses --------------------------------


def test_2_a_category_that_was_not_offered_is_rejected() -> None:
    with pytest.raises(DecisionProviderError) as raised:
        jev().interpret(fake_response(choice="Plumbing", probabilities={"Plumbing": 1.0}), REQUEST)
    assert raised.value.code == "invalid_category"


@pytest.mark.parametrize(
    "response",
    [
        fake_response(probabilities={"Facilities": 0.5, "IT": 0.1}),  # does not sum to 1
        fake_response(probabilities={"Facilities": math.nan, "IT": 1.0}),
        fake_response(probabilities={"Facilities": 1.2, "IT": -0.2}),
        fake_response(probabilities={"Facilities": 0.9, "Roof": 0.1}),  # option not offered
        fake_response(sufficient=1.5),
        fake_response(consistent=None),  # there is a note, but it was not weighed
        SimpleNamespace(choices={}, nouls={}, model="x", request_id=None),  # missing answers
        SimpleNamespace(model="x"),  # no answers at all
    ],
)
def test_7_malformed_responses_are_rejected(response: Any) -> None:
    with pytest.raises(DecisionProviderError) as raised:
        jev().interpret(response, REQUEST)
    assert raised.value.code in ("invalid_response", "invalid_category")


# --- 6. Jev timeout and other failures (SDK errors mapped to safe codes) -------------


class _RaisingClient:
    def __init__(self, error: BaseException) -> None:
        self._error = error

    def __call__(self, **_: Any) -> "_RaisingClient":
        return self

    def __enter__(self) -> "_RaisingClient":
        raise self._error

    def __exit__(self, *_: Any) -> None:
        return None


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ts.TypeSafeAPITimeoutError.__new__(ts.TypeSafeAPITimeoutError), "timeout"),
        (ts.TypeSafeAPIConnectionError.__new__(ts.TypeSafeAPIConnectionError), "unavailable"),
        (ts.TypeSafeAuthenticationError.__new__(ts.TypeSafeAuthenticationError), "not_authorized"),
        (ts.TypeSafeRateLimitError.__new__(ts.TypeSafeRateLimitError), "rate_limited"),
        (ts.TypeSafeError("bad key"), "not_authorized"),
    ],
)
def test_6_sdk_failures_become_safe_failure_codes(
    monkeypatch: pytest.MonkeyPatch, error: BaseException, code: str
) -> None:
    monkeypatch.setattr(ts, "TypeSafeClient", _RaisingClient(error))
    with pytest.raises(DecisionProviderError) as raised:
        jev().decide(REQUEST)
    assert raised.value.code == code


# --- The policy (3, 4, 5, and the other reasons) -------------------------------------


def policy(decision: Decision | None, chosen: UUID | None = FACILITIES.id) -> Any:
    return evaluate(
        analysis_category_id=FACILITIES.id,
        decision=decision,
        decision_category_id=chosen,
        thresholds=Thresholds(),
    )


def test_a_well_supported_agreeing_decision_may_route() -> None:
    outcome = policy(mock_decision(REQUEST, label="Facilities", probability=0.9))
    assert (outcome.auto_route, outcome.reason) == (True, None)


@pytest.mark.parametrize(
    ("decision", "chosen", "reason"),
    [
        (None, None, "decision_failed"),
        (mock_decision(REQUEST, label=NONE_OF_THESE), None, "decision_no_category"),
        (mock_decision(REQUEST, label="IT"), IT.id, "models_disagree"),
        # 3. Low confidence.
        (
            mock_decision(REQUEST, label="Facilities", probability=0.6),
            FACILITIES.id,
            "low_confidence",
        ),
        # 5. Missing or weak evidence.
        (
            mock_decision(REQUEST, label="Facilities", evidence_sufficient=0.3),
            FACILITIES.id,
            "insufficient_evidence",
        ),
        # 4. Conflicting evidence.
        (
            mock_decision(REQUEST, label="Facilities", evidence_consistent=0.1),
            FACILITIES.id,
            "conflicting_evidence",
        ),
    ],
)
def test_3_4_5_weak_or_conflicting_decisions_go_to_manual_review(
    decision: Decision | None, chosen: UUID | None, reason: str
) -> None:
    outcome = policy(decision, chosen)
    assert (outcome.auto_route, outcome.reason) == (False, reason)


def test_thresholds_come_from_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        _env_file=None,
        decision_provider="mock",
        decision_min_probability=0.95,
        decision_min_evidence=0.5,
        decision_min_consistency=0.4,
    )
    built = get_decision_runner(settings)
    assert built is not None
    assert built.thresholds == Thresholds(0.95, 0.5, 0.4)
    stricter = evaluate(
        analysis_category_id=FACILITIES.id,
        decision=mock_decision(REQUEST, label="Facilities", probability=0.9),
        decision_category_id=FACILITIES.id,
        thresholds=built.thresholds,
    )
    assert stricter.reason == "low_confidence"


def test_the_decision_layer_is_off_unless_configured_and_needs_its_key() -> None:
    assert get_decision_runner(Settings(_env_file=None)) is None
    with pytest.raises(DecisionNotConfigured):
        get_decision_runner(Settings(_env_file=None, decision_provider="jev", typesafe_api_key=""))
    configured = get_decision_runner(
        Settings(_env_file=None, decision_provider="jev", typesafe_api_key="test-key")
    )
    assert configured is not None and configured.provider.name == "typesafe-jev"
    assert configured.provider.model == "jev-1.14.0"  # Pinned, not an alias.


def test_validation_is_applied_to_every_provider_not_only_jev() -> None:
    bad = Decision(
        chosen_label="Roof",
        probabilities={"Roof": 1.0},
        confidence=1.0,
        evidence_sufficient=1.0,
        evidence_consistent=1.0,
    )
    with pytest.raises(DecisionProviderError):
        validate_decision(bad, REQUEST)


# --- Through the real pipeline and routing --------------------------------------------


def test_9_a_confident_agreeing_decision_uses_the_existing_routing_rules(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage, note="Broken charger point")
    run_once(confident_ai(), storage, decision=runner(deciding("Facilities", probability=0.92)))

    # Routed by the admin-configured rule to its team; the category is the agreed one.
    assert state(db, receipt["id"]) == (world["facilities_team"], None)
    row = report_row(db, receipt["id"])
    assert row["category_id"] == world["facilities"] and row["category_confirmed_by"] is None

    (decision,) = decisions(db, receipt["id"])
    assert decision["outcome"] == "auto_route" and decision["outcome_reason"] is None
    assert decision["chosen_category_id"] == world["facilities"]
    assert decision["probabilities"]["Facilities"] == 0.92  # Raw evidence kept for audit.
    assert decision["analysis_id"] == analyses(db, receipt["id"])[0]["id"]


@pytest.mark.parametrize(
    ("behavior", "reason"),
    [
        (deciding("IT"), "models_disagree"),
        (deciding(None, probability=0.55), "low_confidence"),
        (deciding(None, evidence_sufficient=0.2), "insufficient_evidence"),
        (deciding(None, evidence_consistent=0.1), "conflicting_evidence"),
        (deciding(NONE_OF_THESE), "decision_no_category"),
        (failing_decision("timeout"), "decision_failed"),
        (failing_decision("invalid_response"), "decision_failed"),
        (lambda request: (_ for _ in ()).throw(RuntimeError("bug")), "decision_failed"),
    ],
)
def test_8_every_unsupported_decision_falls_back_to_manual_review(
    client: TestClient,
    db: Db,
    storage: FakeStorage,
    queue: Any,
    world: dict[str, Any],
    behavior: Any,
    reason: str,
) -> None:
    receipt = submit(client, db, storage, note="Broken charger point")
    run_once(confident_ai(), storage, decision=runner(behavior))
    assert state(db, receipt["id"]) == (world["review_team"], reason)
    # Never an automatic route to a working team, and the AI category is not applied.
    assert report_row(db, receipt["id"])["category_id"] is None
    (decision,) = decisions(db, receipt["id"])
    assert decision["outcome"] == "manual_review"


def test_6_a_jev_timeout_is_recorded_as_a_failed_decision(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage)
    run_once(confident_ai(), storage, decision=runner(failing_decision("timeout")))
    (decision,) = decisions(db, receipt["id"])
    assert (decision["processing_status"], decision["error_message"]) == ("failed", "timeout")
    assert decision["probabilities"] is None and decision["chosen_label"] is None
    # The analysis itself is untouched and still succeeded.
    assert analyses(db, receipt["id"])[0]["processing_status"] == "succeeded"


def test_8_with_the_decision_layer_off_nothing_routes_automatically(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage)
    run_once(confident_ai(), storage, decision=None)
    assert state(db, receipt["id"]) == (world["review_team"], "decision_unavailable")
    assert decisions(db, receipt["id"]) == []


def test_an_uncertain_analysis_is_not_sent_for_a_decision(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage)
    provider = MockDecisionProvider()
    run_once(
        confident_ai(uncertain=True, uncertainty_reason="Blurry."),
        storage,
        decision=DecisionRunner(provider=provider),
    )
    assert provider.requests == []  # No cost, and nothing to decide.
    assert state(db, receipt["id"]) == (world["review_team"], "uncertain")


@pytest.mark.parametrize(
    ("evidence", "reason"),
    [
        ({"photo_quality": "unclear"}, "The photo does not clearly show the issue."),
        ({"note_agreement": "conflicts"}, "The note describes a different issue from the photo."),
    ],
)
def test_4_5_weak_evidence_from_the_image_analysis_is_always_uncertain(
    client: TestClient,
    db: Db,
    storage: FakeStorage,
    queue: Any,
    world: dict[str, Any],
    evidence: dict[str, str],
    reason: str,
) -> None:
    receipt = submit(client, db, storage, note="Water leak")
    run_once(confident_ai(**evidence), storage)  # A decision would agree; it is not asked.
    (row,) = analyses(db, receipt["id"])
    assert row["is_uncertain"] and row["uncertainty_reason"] == reason
    assert state(db, receipt["id"]) == (world["review_team"], "uncertain")


def test_the_evidence_sent_is_the_normalized_evidence_not_the_summary(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    submit(client, db, storage, note="  Broken charger point  ")
    provider = MockDecisionProvider()
    run_once(
        confident_ai(visible_evidence=["An outlet cover appears open"], summary="It is wrecked."),
        storage,
        decision=DecisionRunner(provider=provider),
    )
    (sent,) = provider.requests
    assert sent.visible_evidence == ("An outlet cover appears open",)
    assert sent.note == "Broken charger point"
    assert sent.location_name == "Engineering Building"
    assert "wrecked" not in str(sent)  # The AI-written summary never reaches the decision.
    assert [c.name for c in sent.categories] == ["Facilities", "IT"]  # Active ones only.


def test_the_evidence_fields_are_stored_with_the_analysis(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage)
    run_once(confident_ai(visible_evidence=["A light fixture appears damaged"]), storage)
    (row,) = analyses(db, receipt["id"])
    assert row["visible_evidence"] == ["A light fixture appears damaged"]
    assert (row["photo_quality"], row["note_agreement"]) == ("clear", "agrees")


# --- 10, 11. Human override -----------------------------------------------------------


def test_10_a_staff_confirmed_category_overrides_and_the_ai_record_is_kept(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage, note="Broken charger point")
    run_once(confident_ai(), storage, decision=runner(deciding("IT")))  # They disagree.
    assert state(db, receipt["id"]) == (world["review_team"], "models_disagree")

    # The reviewer decides: IT, sent to the IT team. Routing uses the staff category.
    response = client.post(
        f"/reports/{receipt['id']}/route",
        headers=auth_as(world["reviewer"]),
        json={"category_id": str(world["it"]), "team_id": str(world["it_team"])},
    )
    assert response.status_code == 200
    assert state(db, receipt["id"]) == (world["it_team"], None)
    row = report_row(db, receipt["id"])
    assert row["category_id"] == world["it"] and row["category_confirmed_by"] == world["reviewer"]

    # The original AI suggestion and bounded decision are kept unchanged for audit.
    assert analyses(db, receipt["id"])[0]["suggested_category_id"] == world["facilities"]
    (decision,) = decisions(db, receipt["id"])
    assert decision["chosen_category_id"] == world["it"]
    assert decision["outcome_reason"] == "models_disagree"

    # The student sees it as staff-confirmed.
    view = client.get(f"/reports/{receipt['id']}", headers=auth_as(receipt["submitter_id"]))
    assert view.json()["category"] == {"name": "IT", "source": "staff", "uncertain": False}


def test_11_an_ai_retry_never_overwrites_a_staff_confirmed_category(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage)
    run_once(confident_ai(), storage, decision=runner(failing_decision("timeout")))
    # In review; a reviewer confirms the category without routing it yet.
    confirm = client.put(
        f"/reports/{receipt['id']}/category",
        headers=auth_as(world["reviewer"]),
        json={"category_id": str(world["it"])},
    )
    assert confirm.status_code == 200

    # A retry produces a confident, agreeing Facilities result...
    retry = client.post(f"/reports/{receipt['id']}/analysis", headers=auth_as(world["reviewer"]))
    assert retry.status_code == 202
    run_once(confident_ai(), storage)

    # ...but the staff decision stands: not rerouted, category unchanged.
    row = report_row(db, receipt["id"])
    assert row["category_id"] == world["it"] and row["category_confirmed_by"] == world["reviewer"]
    assert state(db, receipt["id"]) == (world["review_team"], "decision_failed")
    assert len(analyses(db, receipt["id"])) == 2  # The retry itself is still recorded.


# --- 12, 13, 14. The rest of the system keeps working --------------------------------


def test_12_a_report_is_accepted_and_kept_while_jev_is_unavailable(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage, note="Broken charger point")
    assert receipt["reference_code"].startswith("RPT-")
    run_once(confident_ai(), storage, decision=runner(failing_decision("unavailable")))
    status = db.execute(
        "select status::text from public.reports where id = %s", (receipt["id"],)
    ).fetchone()["status"]
    assert status == "assigned"  # Assigned to the review team, never lost.
    assert state(db, receipt["id"]) == (world["review_team"], "decision_failed")
    student_view = client.get(f"/reports/{receipt['id']}", headers=auth_as(receipt["submitter_id"]))
    assert student_view.status_code == 200


def test_13_duplicate_detection_still_runs_with_the_decision_layer(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    first = submit(client, db, storage, note="Broken charger point by the stairs")
    run_once(confident_ai(), storage, decision=runner(failing_decision("timeout")))
    second = submit(
        client, db, storage, note="Broken charger point by the stairs", location_name="Annex"
    )
    db.execute(  # The same place as the first report.
        "update public.reports set location_id = (select location_id from public.reports"
        " where id = %s) where id = %s",
        (first["id"], second["id"]),
    )
    run_once(confident_ai(), storage, decision=runner(failing_decision("timeout")))
    pairs = db.execute(
        "select report_id, candidate_report_id from public.duplicate_candidates"
    ).fetchall()
    assert {(str(p["report_id"]), str(p["candidate_report_id"])) for p in pairs} == {
        (second["id"], first["id"])
    }


def test_14_safety_priority_still_holds_whatever_the_decision(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage)
    run_once(
        confident_ai(priority="low", potential_safety_hazard=True),
        storage,
        decision=runner(failing_decision("timeout")),
    )
    (row,) = analyses(db, receipt["id"])
    assert row["suggested_priority"] == "high" and row["is_potential_safety_hazard"]
    assert state(db, receipt["id"]) == (world["review_team"], "decision_failed")


def test_an_analysis_failure_records_no_decision(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage)
    provider = MockDecisionProvider()
    run_once(
        MockProvider(always_fail("unavailable", retryable=False)),
        storage,
        decision=DecisionRunner(provider=provider),
    )
    assert provider.requests == [] and decisions(db, receipt["id"]) == []
    assert state(db, receipt["id"]) == (world["review_team"], "ai_failed")


# --- Staff view ------------------------------------------------------------------------


def test_staff_see_the_evidence_and_the_decision_apart_from_the_summary(
    client: TestClient, db: Db, storage: FakeStorage, queue: Any, world: dict[str, Any]
) -> None:
    receipt = submit(client, db, storage, note="Broken charger point")
    run_once(
        confident_ai(visible_evidence=["An outlet cover appears open"]),
        storage,
        decision=runner(deciding("IT", probability=0.7)),
    )
    view = client.get(
        f"/reports/{receipt['id']}/analysis", headers=auth_as(world["reviewer"])
    ).json()
    assert view["visible_evidence"] == ["An outlet cover appears open"]
    assert (view["photo_quality"], view["note_agreement"]) == ("clear", "agrees")
    decision = view["decision"]
    assert decision["chosen_category"]["name"] == "IT" and decision["probability"] == 0.7
    assert decision["outcome"] == "manual_review"
    assert decision["outcome_reason"] == "models_disagree"
    assert set(decision["probabilities"]) == {"Facilities", "IT", NONE_OF_THESE}
    # Students never get the staff analysis or the decision.
    student = client.get(
        f"/reports/{receipt['id']}/analysis", headers=auth_as(receipt["submitter_id"])
    )
    assert student.status_code in (403, 404)
    assert (
        "decision"
        not in client.get(
            f"/reports/{receipt['id']}", headers=auth_as(receipt["submitter_id"])
        ).json()
    )
