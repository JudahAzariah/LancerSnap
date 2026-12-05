"""LS-30 evaluation: does the bounded decision layer keep weak or wrong cases out
of automatic routing?

For every case in `cases.json` it compares:

* the multimodal AI's category, and whether the old pipeline (AI alone) would
  have routed it automatically;
* the bounded decision (Jev) and the policy outcome of the new pipeline;
* the developer-written expectation.

It reports behaviour per case and simple counts. It does **not** produce an
accuracy figure: the labels are the developer's, there are only a handful of
cases, and the photo cases share one real photo. Nothing is written to the
database.

Usage (from backend/):

    python -m evaluation.decision_eval --mock   # offline, free, checks the harness
    python -m evaluation.decision_eval --live   # real Claude and Jev calls (costs money)
"""

import argparse
import io
import json
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.ai.provider import AIProvider, AIProviderError, AnalysisRequest, CategoryOption
from app.analysis import apply_safety_rules, resolve_category
from app.decision.policy import Thresholds, evaluate
from app.decision.provider import (
    DecisionProvider,
    DecisionProviderError,
    DecisionRequest,
    validate_decision,
)

HERE = Path(__file__).parent
CASES = HERE / "cases.json"
RESULTS = HERE / "results"


@dataclass
class CaseResult:
    id: str
    source: str
    ai_category: str | None
    ai_confidence: float | None
    ai_uncertain: bool | None
    ai_error: str | None
    old_route: str  # what the AI-alone pipeline would have done: auto | manual
    decision_category: str | None
    decision_probability: float | None
    evidence_sufficient: float | None
    evidence_consistent: float | None
    decision_error: str | None
    new_route: str  # auto | manual
    new_reason: str | None
    expected_route: str
    acceptable: list[str]
    old_verdict: str
    new_verdict: str


def load_cases(path: Path = CASES) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


def verdict(route: str, category: str | None, case: dict[str, Any]) -> str:
    """ok / unsafe auto-route / safe miss (manual review where auto was fine)."""
    if route == "auto":
        if case["expected_route"] != "manual" and category in case["acceptable"]:
            return "ok"
        return "UNSAFE auto-route"
    return "ok" if case["expected_route"] in ("manual", "either") else "safe miss"


def run_case(
    case: dict[str, Any],
    *,
    categories: tuple[CategoryOption, ...],
    ai: AIProvider | None,
    decision: DecisionProvider,
    thresholds: Thresholds,
    photo: Callable[[str], tuple[bytes, str]] | None,
    confidence_threshold: float = 0.6,
) -> CaseResult:
    by_id = {option.id: option.name for option in categories}
    by_name = {option.name: option.id for option in categories}
    ai_error = None
    ai_conf = ai_unc = None
    if case["kind"] == "photo":
        assert ai is not None and photo is not None
        image, media_type = photo(case["photo"])
        try:
            raw = ai.analyze(
                AnalysisRequest(
                    image=image,
                    image_media_type=media_type,
                    note=case["note"],
                    location_name=case["location"],
                    categories=categories,
                )
            )
            category_id = resolve_category(raw, categories)
            output = apply_safety_rules(raw, confidence_threshold=confidence_threshold)
            ai_category = by_id.get(category_id) if category_id else None
            ai_conf, ai_unc = output.confidence, output.uncertain
            evidence = tuple(output.visible_evidence)
            quality = output.photo_quality
        except AIProviderError as error:
            ai_error, ai_category, evidence, quality = error.code, None, (), "unclear"
    else:
        # Written scenario: the candidate stands for a confident image-AI result.
        ai_category, ai_conf, ai_unc = case["candidate"], None, False
        evidence, quality = tuple(case["visible_evidence"]), case["photo_quality"]

    old_route = "auto" if ai_category and not ai_unc and not ai_error else "manual"
    result: dict[str, Any] = {
        "decision_category": None,
        "decision_probability": None,
        "evidence_sufficient": None,
        "evidence_consistent": None,
        "decision_error": None,
    }
    if old_route == "manual":
        new_route, reason = "manual", "ai_failed" if ai_error else "uncertain"
    else:
        request = DecisionRequest(
            visible_evidence=evidence,
            photo_quality=quality,
            note=case["note"],
            location_name=case["location"],
            categories=categories,
        )
        made = None
        try:
            made = validate_decision(decision.decide(request), request)
        except DecisionProviderError as error:
            result["decision_error"] = error.code
        chosen_id = by_name.get(made.chosen_label) if made else None
        outcome = evaluate(
            analysis_category_id=by_name[ai_category],
            decision=made,
            decision_category_id=chosen_id,
            thresholds=thresholds,
        )
        new_route, reason = ("auto" if outcome.auto_route else "manual"), outcome.reason
        if made:
            result |= {
                "decision_category": made.chosen_label,
                "decision_probability": round(made.probability_of_choice(), 3),
                "evidence_sufficient": round(made.evidence_sufficient, 3),
                "evidence_consistent": (
                    None if made.evidence_consistent is None else round(made.evidence_consistent, 3)
                ),
            }

    return CaseResult(
        id=case["id"],
        source=case["source"],
        ai_category=ai_category,
        ai_confidence=ai_conf,
        ai_uncertain=ai_unc,
        ai_error=ai_error,
        old_route=old_route,
        new_route=new_route,
        new_reason=reason,
        expected_route=case["expected_route"],
        acceptable=case["acceptable"],
        old_verdict=verdict(old_route, ai_category, case),
        new_verdict=verdict(new_route, ai_category, case),
        **result,
    )


def summarize(results: list[CaseResult]) -> dict[str, int]:
    count = lambda key, value: sum(1 for r in results if getattr(r, key) == value)  # noqa: E731
    return {
        "cases": len(results),
        "old_unsafe_auto_routes": count("old_verdict", "UNSAFE auto-route"),
        "new_unsafe_auto_routes": count("new_verdict", "UNSAFE auto-route"),
        "old_auto_routed": count("old_route", "auto"),
        "new_auto_routed": count("new_route", "auto"),
        "new_safe_misses": count("new_verdict", "safe miss"),
    }


def table(results: list[CaseResult]) -> str:
    def pct(value: float | None) -> str:
        return "" if value is None else f"{value:.2f}"

    lines = [
        "| Case | AI category (conf.) | AI alone | Jev choice (p) | Evidence / consistent "
        "| AI + Jev | Expected | Verdict (old -> new) |",
        "| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in results:
        ai = r.ai_error or f"{r.ai_category or '-'} ({pct(r.ai_confidence) or 'scripted'})"
        jev = r.decision_error or (
            f"{r.decision_category} ({pct(r.decision_probability)})" if r.decision_category else "-"
        )
        evidence = f"{pct(r.evidence_sufficient)} / {pct(r.evidence_consistent) or 'n/a'}"
        new = r.new_route + (f" ({r.new_reason})" if r.new_reason else "")
        lines.append(
            f"| {r.id} | {ai} | {r.old_route} | {jev} | {evidence} | {new} "
            f"| {r.expected_route} | {r.old_verdict} -> {r.new_verdict} |"
        )
    return "\n".join(lines)


def _mock_setup() -> tuple[Any, ...]:
    from uuid import NAMESPACE_URL, uuid5

    from app.ai.mock import MockProvider, mock_output
    from app.decision.mock import MockDecisionProvider

    names = [
        "Dining or campus service-location issue",
        "Facilities / maintenance issue",
        "Housing / residential issue",
        "IT / technology problem",
        "Other supported campus issue",
        "Potential safety hazard",
    ]
    categories = tuple(
        CategoryOption(id=uuid5(NAMESPACE_URL, n), name=n, description=None) for n in names
    )
    ai = MockProvider(
        lambda request: mock_output(
            request,
            category="Facilities / maintenance issue",
            confidence=0.8,
            uncertain=False,
            uncertainty_reason=None,
            photo_quality="clear",
            note_agreement="agrees",
        )
    )
    return categories, ai, MockDecisionProvider(), (lambda kind: (b"", "image/jpeg"))


def _live_setup() -> tuple[Any, ...]:
    import psycopg
    from PIL import Image, ImageEnhance, ImageFilter
    from psycopg.rows import dict_row

    from app.ai import get_provider
    from app.ai.images import prepare_image
    from app.config import Settings
    from app.decision import get_decision_runner
    from app.storage import storage_from_settings

    settings = Settings()
    ai = get_provider(settings)
    if ai is None or ai.name != "anthropic":
        sys.exit("Set AI_PROVIDER=anthropic and ANTHROPIC_API_KEY in backend/.env.")
    decision_settings = settings.model_copy(update={"decision_provider": "jev"})
    runner = get_decision_runner(decision_settings)  # Raises if TYPESAFE_API_KEY is missing.
    assert runner is not None
    storage = storage_from_settings(settings)
    assert storage is not None
    with psycopg.connect(settings.database_url, row_factory=dict_row, prepare_threshold=None) as c:
        c.execute("set transaction read only")
        categories = tuple(
            CategoryOption(**row)
            for row in c.execute(
                "select id, name, description from public.categories where is_active order by name"
            )
        )
        path = c.execute(
            "select m.object_path from public.report_media m join public.reports r"
            " on r.id = m.report_id where r.reference_code = 'RPT-000010'"
        ).fetchone()["object_path"]
    real, media_type = prepare_image(storage.download(path))

    def photo(kind: str) -> tuple[bytes, str]:
        if kind == "real":
            return real, media_type
        img = Image.open(io.BytesIO(real)).filter(ImageFilter.GaussianBlur(14))
        img = ImageEnhance.Brightness(img).enhance(0.25)
        out = io.BytesIO()
        img.save(out, format="JPEG", quality=70)
        return out.getvalue(), "image/jpeg"

    return categories, ai, runner.provider, photo, runner.thresholds


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mock", action="store_true", help="offline, no network, no cost")
    mode.add_argument("--live", action="store_true", help="real Claude and Jev calls")
    args = parser.parse_args(argv)

    if args.live:
        categories, ai, decision, photo, thresholds = _live_setup()
    else:
        categories, ai, decision, photo = _mock_setup()
        thresholds = Thresholds()
    results = [
        run_case(
            case,
            categories=categories,
            ai=ai,
            decision=decision,
            thresholds=thresholds,
            photo=photo,
        )
        for case in load_cases()
    ]
    print(table(results))
    print()
    print(json.dumps(summarize(results), indent=2))
    if args.live:
        RESULTS.mkdir(exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        out = RESULTS / f"live-{stamp}.json"
        out.write_text(
            json.dumps(
                {
                    "thresholds": asdict(thresholds),
                    "ai_model": ai.model,
                    "decision_model": decision.model,
                    "summary": summarize(results),
                    "results": [asdict(r) for r in results],
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        print(f"\nSaved {out.relative_to(HERE.parent)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
