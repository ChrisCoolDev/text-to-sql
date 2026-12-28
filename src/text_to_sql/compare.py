"""Evaluation run comparator seam (Seam 3: compare_runs)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from text_to_sql.evaluation import (
    ALL_EVAL_OUTCOMES,
    EvalConfig,
    EvalOutcome,
    EvalReport,
    QuestionEvalResult,
    load_eval_report,
)


@dataclass(frozen=True)
class RunMeta:
    config: EvalConfig
    timestamp_utc: str
    total_questions: int


@dataclass(frozen=True)
class MetricDelta[T: (int, float)]:
    value_a: T
    value_b: T
    delta: T


@dataclass(frozen=True)
class OptionalIntDelta:
    value_a: int | None
    value_b: int | None
    delta: int | None


@dataclass(frozen=True)
class QuestionDiff:
    id: str
    question: str
    outcome_a: EvalOutcome
    outcome_b: EvalOutcome
    sql_b: str | None
    detail_b: str | None


@dataclass(frozen=True)
class RunComparison:
    run_a: RunMeta
    run_b: RunMeta
    common_question_count: int
    unchanged_count: int
    only_in_a: tuple[str, ...]
    only_in_b: tuple[str, ...]
    seed_profile_mismatch: bool
    benchmark_name_mismatch: bool
    warnings: tuple[str, ...]
    exact_match_count: MetricDelta[int]
    exact_match_rate: MetricDelta[float]
    total_latency_ms: MetricDelta[float]
    avg_latency_ms: MetricDelta[float]
    prompt_tokens: OptionalIntDelta
    completion_tokens: OptionalIntDelta
    outcome_deltas: dict[EvalOutcome, MetricDelta[int]]
    regressions: tuple[QuestionDiff, ...]
    gains: tuple[QuestionDiff, ...]
    error_category_changes: tuple[QuestionDiff, ...]

    @property
    def compatible(self) -> bool:
        return (
            not self.seed_profile_mismatch
            and not self.only_in_a
            and not self.only_in_b
        )


def _optional_int_delta(a: int | None, b: int | None) -> OptionalIntDelta:
    delta = None if (a is None or b is None) else b - a
    return OptionalIntDelta(value_a=a, value_b=b, delta=delta)


def _index_results(report: EvalReport, label: str) -> dict[str, QuestionEvalResult]:
    indexed: dict[str, QuestionEvalResult] = {}
    for res in report.results:
        if res.id in indexed:
            raise ValueError(f"{label}: duplicate question id {res.id!r} in results.")
        indexed[res.id] = res
    return indexed


def _format_result_detail(res: QuestionEvalResult) -> str | None:
    if res.refused:
        return f"REFUSAL: {res.refusal_reason}" if res.refusal_reason else "REFUSAL"
    return res.error_message


def compare_runs(
    run_a: EvalReport | Path,
    run_b: EvalReport | Path,
) -> RunComparison:
    """Compare two evaluation runs (B relative to A), flagging any comparability mismatches."""
    report_a = load_eval_report(run_a) if isinstance(run_a, Path) else run_a
    report_b = load_eval_report(run_b) if isinstance(run_b, Path) else run_b

    by_id_a = _index_results(report_a, "run_a")
    by_id_b = _index_results(report_b, "run_b")
    only_in_a = tuple(sorted(set(by_id_a) - set(by_id_b)))
    only_in_b = tuple(sorted(set(by_id_b) - set(by_id_a)))
    seed_mismatch = report_a.config.seed_profile != report_b.config.seed_profile
    benchmark_mismatch = report_a.config.benchmark_name != report_b.config.benchmark_name

    common_ids = [res.id for res in report_a.results if res.id in by_id_b]

    warnings: list[str] = []
    if seed_mismatch:
        warnings.append(
            f"Profil de seed différent : run A={report_a.config.seed_profile!r} "
            f"vs run B={report_b.config.seed_profile!r}."
        )
    if benchmark_mismatch:
        warnings.append(
            f"Nom de benchmark différent : run A={report_a.config.benchmark_name!r} "
            f"vs run B={report_b.config.benchmark_name!r}."
        )
    if only_in_a or only_in_b:
        parts: list[str] = []
        if only_in_a:
            parts.append(f"uniquement dans A ({len(only_in_a)}): {', '.join(only_in_a)}")
        if only_in_b:
            parts.append(f"uniquement dans B ({len(only_in_b)}): {', '.join(only_in_b)}")
        warnings.append(
            "Ensembles de questions différents ("
            + " ; ".join(parts)
            + "). Les métriques globales et la taxonomie reflètent chaque run complet ; "
            f"les régressions/gains portent uniquement sur les {len(common_ids)} questions communes."
        )

    regressions: list[QuestionDiff] = []
    gains: list[QuestionDiff] = []
    error_changes: list[QuestionDiff] = []
    unchanged_count = 0

    for qid in common_ids:
        res_a = by_id_a[qid]
        res_b = by_id_b[qid]
        if res_a.outcome == res_b.outcome:
            unchanged_count += 1
            continue

        diff = QuestionDiff(
            id=qid,
            question=res_a.question,
            outcome_a=res_a.outcome,
            outcome_b=res_b.outcome,
            sql_b=res_b.predicted_sql,
            detail_b=_format_result_detail(res_b),
        )
        if res_a.outcome == "exact_match":
            regressions.append(diff)
        elif res_b.outcome == "exact_match":
            gains.append(diff)
        else:
            error_changes.append(diff)

    sum_a = report_a.summary
    sum_b = report_b.summary
    outcome_deltas = {
        outcome: MetricDelta(
            value_a=sum_a.outcome_counts[outcome],
            value_b=sum_b.outcome_counts[outcome],
            delta=sum_b.outcome_counts[outcome] - sum_a.outcome_counts[outcome],
        )
        for outcome in ALL_EVAL_OUTCOMES
    }

    return RunComparison(
        run_a=RunMeta(
            config=report_a.config,
            timestamp_utc=report_a.timestamp_utc,
            total_questions=sum_a.total_questions,
        ),
        run_b=RunMeta(
            config=report_b.config,
            timestamp_utc=report_b.timestamp_utc,
            total_questions=sum_b.total_questions,
        ),
        common_question_count=len(common_ids),
        unchanged_count=unchanged_count,
        only_in_a=only_in_a,
        only_in_b=only_in_b,
        seed_profile_mismatch=seed_mismatch,
        benchmark_name_mismatch=benchmark_mismatch,
        warnings=tuple(warnings),
        exact_match_count=MetricDelta(
            value_a=sum_a.exact_match_count,
            value_b=sum_b.exact_match_count,
            delta=sum_b.exact_match_count - sum_a.exact_match_count,
        ),
        exact_match_rate=MetricDelta(
            value_a=sum_a.exact_match_rate,
            value_b=sum_b.exact_match_rate,
            delta=sum_b.exact_match_rate - sum_a.exact_match_rate,
        ),
        total_latency_ms=MetricDelta(
            value_a=sum_a.total_latency_ms,
            value_b=sum_b.total_latency_ms,
            delta=sum_b.total_latency_ms - sum_a.total_latency_ms,
        ),
        avg_latency_ms=MetricDelta(
            value_a=sum_a.avg_latency_ms,
            value_b=sum_b.avg_latency_ms,
            delta=sum_b.avg_latency_ms - sum_a.avg_latency_ms,
        ),
        prompt_tokens=_optional_int_delta(
            sum_a.total_prompt_tokens, sum_b.total_prompt_tokens
        ),
        completion_tokens=_optional_int_delta(
            sum_a.total_completion_tokens, sum_b.total_completion_tokens
        ),
        outcome_deltas=outcome_deltas,
        regressions=tuple(regressions),
        gains=tuple(gains),
        error_category_changes=tuple(error_changes),
    )
