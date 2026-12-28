"""Tests at Seam 3: compare_runs and load_eval_report on controlled JSON eval reports."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from text_to_sql.compare import compare_runs
from text_to_sql.db import QueryErrorKind
from text_to_sql.evaluation import (
    ALL_EVAL_OUTCOMES,
    EVAL_REPORT_SCHEMA_VERSION,
    EvalConfig,
    EvalOutcome,
    EvalReport,
    EvalSummary,
    QuestionEvalResult,
    TagStats,
    load_eval_report,
    save_eval_report,
)


def _make_question_result(
    qid: str,
    outcome: EvalOutcome,
    *,
    latency_ms: float = 100.0,
    prompt_tokens: int | None = 100,
    completion_tokens: int | None = 20,
    predicted_sql: str | None = "SELECT 1",
    error_message: str | None = None,
) -> QuestionEvalResult:
    error_kind: QueryErrorKind | None = None
    if outcome == "safety_violation":
        error_kind = "safety_violation"
    elif outcome == "syntax_or_runtime_error":
        error_kind = "syntax_or_runtime_error"

    refused = outcome == "false_refusal"
    failed_or_refused = refused or error_kind is not None
    predicted_row_count: int | None
    if failed_or_refused:
        predicted_row_count = None
    elif outcome == "empty_result":
        predicted_row_count = 0
    else:
        predicted_row_count = 1

    return QuestionEvalResult(
        id=qid,
        question=f"Question {qid}",
        difficulty="medium",
        tags=("test",),
        ordered=False,
        unanswerable=False,
        outcome=outcome,
        predicted_sql=None if refused else predicted_sql,
        oracle_sql="SELECT 1",
        refused=refused,
        refusal_reason="Refus de test." if refused else None,
        error_kind=error_kind,
        error_message=error_message,
        predicted_row_count=predicted_row_count,
        oracle_row_count=1,
        latency_ms=latency_ms,
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
    )


def _write_report(
    output_dir: Path,
    *,
    mode: str = "baseline",
    model: str = "gemini-3.5-flash-lite",
    with_glossary: bool = False,
    seed_profile: str = "small",
    benchmark_name: str = "full-v1",
    timestamp_utc: str = "2026-12-28T08:00:00Z",
    git_revision: str = "abc1234",
    results: list[QuestionEvalResult],
) -> Path:
    counts: dict[EvalOutcome, int] = {outcome: 0 for outcome in ALL_EVAL_OUTCOMES}
    for res in results:
        counts[res.outcome] += 1
    total = len(results)
    exact = counts["exact_match"]
    total_latency = sum(res.latency_ms for res in results)
    prompt_vals = [res.prompt_tokens for res in results if res.prompt_tokens is not None]
    comp_vals = [
        res.completion_tokens for res in results if res.completion_tokens is not None
    ]

    tag_breakdown: dict[str, TagStats] = {}
    for tag in sorted({t for res in results for t in res.tags}):
        tagged = [res for res in results if tag in res.tags]
        tag_counts: dict[EvalOutcome, int] = {outcome: 0 for outcome in ALL_EVAL_OUTCOMES}
        for res in tagged:
            tag_counts[res.outcome] += 1
        tag_exact = tag_counts["exact_match"]
        tag_breakdown[tag] = TagStats(
            total=len(tagged),
            exact_match_count=tag_exact,
            exact_match_rate=tag_exact / len(tagged),
            outcome_counts=tag_counts,
        )

    report = EvalReport(
        schema_version=EVAL_REPORT_SCHEMA_VERSION,
        timestamp_utc=timestamp_utc,
        config=EvalConfig(
            mode=mode,
            model=model,
            with_glossary=with_glossary,
            seed_profile=seed_profile,
            git_revision=git_revision,
            benchmark_name=benchmark_name,
        ),
        summary=EvalSummary(
            total_questions=total,
            exact_match_count=exact,
            exact_match_rate=exact / total,
            outcome_counts=counts,
            tag_breakdown=tag_breakdown,
            total_latency_ms=total_latency,
            avg_latency_ms=total_latency / total,
            total_prompt_tokens=sum(prompt_vals) if prompt_vals else None,
            total_completion_tokens=sum(comp_vals) if comp_vals else None,
        ),
        results=tuple(results),
    )
    return save_eval_report(report, output_dir=output_dir)


def test_compare_runs_identifies_regressions_gains_category_changes_and_metric_deltas(
    tmp_path: Path,
) -> None:
    run_a = _write_report(
        tmp_path / "run_a",
        mode="baseline",
        with_glossary=False,
        timestamp_utc="2026-12-28T08:00:00Z",
        results=[
            _make_question_result(
                "q1", "exact_match", latency_ms=100.0, prompt_tokens=200, completion_tokens=30
            ),
            _make_question_result(
                "q2", "exact_match", latency_ms=120.0, prompt_tokens=220, completion_tokens=35
            ),
            _make_question_result(
                "q3", "wrong_result", latency_ms=150.0, prompt_tokens=240, completion_tokens=40
            ),
            _make_question_result(
                "q4", "empty_result", latency_ms=130.0, prompt_tokens=210, completion_tokens=25
            ),
            _make_question_result(
                "q5",
                "syntax_or_runtime_error",
                latency_ms=100.0,
                prompt_tokens=230,
                completion_tokens=20,
                error_message="column foo does not exist",
            ),
        ],
    )
    run_b = _write_report(
        tmp_path / "run_b",
        mode="agent",
        with_glossary=True,
        timestamp_utc="2026-12-28T08:10:00Z",
        results=[
            _make_question_result(
                "q1", "exact_match", latency_ms=250.0, prompt_tokens=600, completion_tokens=80
            ),
            _make_question_result(
                "q2", "wrong_result", latency_ms=300.0, prompt_tokens=700, completion_tokens=90
            ),
            _make_question_result(
                "q3", "exact_match", latency_ms=280.0, prompt_tokens=650, completion_tokens=85
            ),
            _make_question_result(
                "q4", "exact_match", latency_ms=270.0, prompt_tokens=620, completion_tokens=75
            ),
            _make_question_result(
                "q5", "wrong_result", latency_ms=200.0, prompt_tokens=530, completion_tokens=70
            ),
        ],
    )

    comp = compare_runs(run_a, run_b)

    assert comp.compatible is True
    assert comp.warnings == ()
    assert comp.common_question_count == 5
    assert comp.unchanged_count == 1

    # Exact match: 2/5 (0.4) -> 3/5 (0.6), delta = +1 (+0.2)
    assert comp.exact_match_count.value_a == 2
    assert comp.exact_match_count.value_b == 3
    assert comp.exact_match_count.delta == 1
    assert comp.exact_match_rate.value_a == pytest.approx(0.4)
    assert comp.exact_match_rate.value_b == pytest.approx(0.6)
    assert comp.exact_match_rate.delta == pytest.approx(0.2)

    # Latency: total 600 -> 1300 (+700), avg 120 -> 260 (+140)
    assert comp.total_latency_ms.value_a == pytest.approx(600.0)
    assert comp.total_latency_ms.value_b == pytest.approx(1300.0)
    assert comp.total_latency_ms.delta == pytest.approx(700.0)
    assert comp.avg_latency_ms.value_a == pytest.approx(120.0)
    assert comp.avg_latency_ms.value_b == pytest.approx(260.0)
    assert comp.avg_latency_ms.delta == pytest.approx(140.0)

    # Tokens: prompt 1100 -> 3100 (+2000), completion 150 -> 400 (+250)
    assert comp.prompt_tokens.value_a == 1100
    assert comp.prompt_tokens.value_b == 3100
    assert comp.prompt_tokens.delta == 2000
    assert comp.completion_tokens.value_a == 150
    assert comp.completion_tokens.value_b == 400
    assert comp.completion_tokens.delta == 250

    # Outcome taxonomy evolution
    assert set(comp.outcome_deltas) == set(ALL_EVAL_OUTCOMES)
    assert comp.outcome_deltas["exact_match"].delta == 1
    assert comp.outcome_deltas["wrong_result"].delta == 1  # 1 -> 2
    assert comp.outcome_deltas["empty_result"].delta == -1  # 1 -> 0
    assert comp.outcome_deltas["syntax_or_runtime_error"].delta == -1  # 1 -> 0
    assert comp.outcome_deltas["safety_violation"].delta == 0

    # Regressions, gains, error category changes
    assert [(d.id, d.outcome_a, d.outcome_b) for d in comp.regressions] == [
        ("q2", "exact_match", "wrong_result")
    ]
    assert [(d.id, d.outcome_a, d.outcome_b) for d in comp.gains] == [
        ("q3", "wrong_result", "exact_match"),
        ("q4", "empty_result", "exact_match"),
    ]
    assert [(d.id, d.outcome_a, d.outcome_b) for d in comp.error_category_changes] == [
        ("q5", "syntax_or_runtime_error", "wrong_result")
    ]


def test_compare_runs_handles_missing_token_counts_and_accepts_loaded_reports(
    tmp_path: Path,
) -> None:
    run_a = _write_report(
        tmp_path / "a",
        results=[
            _make_question_result(
                "q1", "exact_match", prompt_tokens=None, completion_tokens=None
            )
        ],
    )
    run_b = _write_report(
        tmp_path / "b",
        results=[
            _make_question_result(
                "q1", "exact_match", prompt_tokens=150, completion_tokens=25
            )
        ],
    )

    loaded_a = load_eval_report(run_a)
    loaded_b = load_eval_report(run_b)
    assert "test" in loaded_a.summary.tag_breakdown

    comp = compare_runs(loaded_a, loaded_b)
    assert comp.prompt_tokens.value_a is None
    assert comp.prompt_tokens.value_b == 150
    assert comp.prompt_tokens.delta is None
    assert comp.completion_tokens.value_a is None
    assert comp.completion_tokens.value_b == 25
    assert comp.completion_tokens.delta is None
    assert comp.regressions == ()
    assert comp.gains == ()
    assert comp.error_category_changes == ()
    assert comp.unchanged_count == 1


def test_compare_runs_flags_question_set_and_seed_profile_mismatches_explicitly(
    tmp_path: Path,
) -> None:
    run_a = _write_report(
        tmp_path / "small",
        seed_profile="small",
        benchmark_name="bench-v1",
        results=[
            _make_question_result("q1", "exact_match"),
            _make_question_result("q2", "wrong_result"),
            _make_question_result("q_only_a", "exact_match"),
        ],
    )
    run_b = _write_report(
        tmp_path / "large",
        seed_profile="large",
        benchmark_name="bench-v2",
        results=[
            _make_question_result("q1", "wrong_result"),
            _make_question_result("q2", "exact_match"),
            _make_question_result("q_only_b", "empty_result"),
        ],
    )

    comp = compare_runs(run_a, run_b)

    assert comp.compatible is False
    assert comp.seed_profile_mismatch is True
    assert comp.benchmark_name_mismatch is True
    assert comp.only_in_a == ("q_only_a",)
    assert comp.only_in_b == ("q_only_b",)
    assert comp.common_question_count == 2
    assert len(comp.warnings) == 3
    joined = "\n".join(comp.warnings)
    assert "small" in joined and "large" in joined
    assert "q_only_a" in joined and "q_only_b" in joined
    assert "bench-v1" in joined and "bench-v2" in joined
    assert "run complet" in joined

    # Question-level diffs still cover the common questions accurately
    assert [(d.id, d.outcome_a, d.outcome_b) for d in comp.regressions] == [
        ("q1", "exact_match", "wrong_result")
    ]
    assert [(d.id, d.outcome_a, d.outcome_b) for d in comp.gains] == [
        ("q2", "wrong_result", "exact_match")
    ]


def test_load_eval_report_rejects_missing_or_corrupted_reports(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Unable to read"):
        load_eval_report(tmp_path / "missing.json")

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid JSON"):
        load_eval_report(bad_json)

    valid_path = _write_report(
        tmp_path / "valid",
        results=[_make_question_result("q1", "exact_match")],
    )
    raw = json.loads(valid_path.read_text(encoding="utf-8"))

    bad_version = tmp_path / "v99.json"
    bad_version.write_text(json.dumps({**raw, "schema_version": 99}), encoding="utf-8")
    with pytest.raises(ValueError, match="schema_version"):
        load_eval_report(bad_version)

    inconsistent_total = tmp_path / "inconsistent_total.json"
    inconsistent_payload = json.loads(valid_path.read_text(encoding="utf-8"))
    inconsistent_payload["summary"]["total_questions"] = 5
    inconsistent_total.write_text(json.dumps(inconsistent_payload), encoding="utf-8")
    with pytest.raises(ValueError, match="total_questions"):
        load_eval_report(inconsistent_total)

    inconsistent_counts = tmp_path / "inconsistent_counts.json"
    counts_payload = json.loads(valid_path.read_text(encoding="utf-8"))
    counts_payload["summary"]["outcome_counts"]["exact_match"] = 0
    counts_payload["summary"]["outcome_counts"]["wrong_result"] = 1
    inconsistent_counts.write_text(json.dumps(counts_payload), encoding="utf-8")
    with pytest.raises(ValueError, match="outcome_counts"):
        load_eval_report(inconsistent_counts)
