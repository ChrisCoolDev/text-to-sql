"""Evaluation harness seam (Seam 3): benchmark loader, taxonomy classification, and JSON reports."""

from __future__ import annotations

import json
import os
import re
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, cast, get_args

from text_to_sql.ask import AskResult
from text_to_sql.comparator import results_equal
from text_to_sql.db import DatabaseExecutor, QueryErrorKind

DEFAULT_BENCHMARK_PATH = Path(__file__).resolve().parent / "benchmarks" / "full.json"
DEFAULT_OUTPUT_DIR = Path("runs")
EVAL_REPORT_SCHEMA_VERSION = 1
_FILENAME_SAFE_RE = re.compile(r"[^a-zA-Z0-9_-]+")

EvalOutcome = Literal[
    "exact_match",
    "syntax_or_runtime_error",
    "safety_violation",
    "empty_result",
    "wrong_result",
    "unanswerable_hallucination",
    "false_refusal",
]
ALL_EVAL_OUTCOMES: tuple[EvalOutcome, ...] = get_args(EvalOutcome)
_VALID_OUTCOMES: frozenset[str] = frozenset(ALL_EVAL_OUTCOMES)

Difficulty = Literal["easy", "medium", "hard"]
_VALID_DIFFICULTIES: frozenset[str] = frozenset(get_args(Difficulty))
_VALID_ERROR_KINDS: frozenset[str] = frozenset(get_args(QueryErrorKind))

QuestionRunner = Callable[[str], AskResult]


class OracleExecutionError(RuntimeError):
    """Raised when a benchmark Oracle SQL query fails on PostgreSQL."""


@dataclass(frozen=True)
class BenchmarkQuestion:
    id: str
    question: str
    oracle_sql: str | None
    ordered: bool = False
    unanswerable: bool = False
    difficulty: Difficulty = "medium"
    tags: tuple[str, ...] = ()
    notes: str = ""

    def __post_init__(self) -> None:
        if not self.id.strip():
            raise ValueError("BenchmarkQuestion.id must not be empty.")
        if not self.question.strip():
            raise ValueError(f"BenchmarkQuestion {self.id!r}: question must not be empty.")
        if self.unanswerable and self.oracle_sql is not None:
            raise ValueError(
                f"BenchmarkQuestion {self.id!r}: unanswerable question must not define oracle_sql."
            )
        if not self.unanswerable and (self.oracle_sql is None or not self.oracle_sql.strip()):
            raise ValueError(
                f"BenchmarkQuestion {self.id!r}: answerable question must define oracle_sql."
            )


@dataclass(frozen=True)
class BenchmarkDataset:
    name: str
    description: str
    questions: tuple[BenchmarkQuestion, ...]


def load_benchmark(path: Path | None = None) -> BenchmarkDataset:
    """Load and validate a versioned JSON benchmark dataset."""
    target = path if path is not None else DEFAULT_BENCHMARK_PATH
    try:
        raw_text = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Unable to read benchmark file {target}: {exc}") from exc

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in benchmark file {target}: {exc}") from exc

    if not isinstance(payload, dict):
        raise ValueError(f"Benchmark file {target} must contain a JSON object.")

    name = payload.get("name")
    description = payload.get("description", "")
    raw_questions = payload.get("questions")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"Benchmark file {target} must define a non-empty string 'name'.")
    if not isinstance(description, str):
        raise ValueError(f"Benchmark file {target}: 'description' must be a string.")
    if not isinstance(raw_questions, list) or not raw_questions:
        raise ValueError(f"Benchmark file {target} must define a non-empty 'questions' list.")

    questions: list[BenchmarkQuestion] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_questions):
        if not isinstance(item, dict):
            raise ValueError(f"Benchmark question #{idx} must be a JSON object.")
        qid = item.get("id")
        qtext = item.get("question")
        oracle_sql = item.get("oracle_sql")
        ordered = item.get("ordered", False)
        unanswerable = item.get("unanswerable", False)
        difficulty = item.get("difficulty", "medium")
        raw_tags = item.get("tags", [])
        notes = item.get("notes", "")

        if not isinstance(qid, str) or not isinstance(qtext, str):
            raise ValueError(f"Benchmark question #{idx} must have string 'id' and 'question'.")
        if oracle_sql is not None and not isinstance(oracle_sql, str):
            raise ValueError(f"Benchmark question {qid!r}: 'oracle_sql' must be a string or null.")
        if not isinstance(ordered, bool) or not isinstance(unanswerable, bool):
            raise ValueError(
                f"Benchmark question {qid!r}: 'ordered' and 'unanswerable' must be booleans."
            )
        if not isinstance(difficulty, str) or difficulty not in _VALID_DIFFICULTIES:
            raise ValueError(
                f"Benchmark question {qid!r}: invalid difficulty {difficulty!r}."
            )
        if not isinstance(raw_tags, list) or not all(isinstance(t, str) for t in raw_tags):
            raise ValueError(f"Benchmark question {qid!r}: 'tags' must be a list of strings.")
        if not isinstance(notes, str):
            raise ValueError(f"Benchmark question {qid!r}: 'notes' must be a string.")
        if qid in seen_ids:
            raise ValueError(f"Duplicate benchmark question id: {qid!r}")
        seen_ids.add(qid)

        questions.append(
            BenchmarkQuestion(
                id=qid,
                question=qtext,
                oracle_sql=oracle_sql,
                ordered=ordered,
                unanswerable=unanswerable,
                difficulty=cast(Difficulty, difficulty),
                tags=tuple(raw_tags),
                notes=notes,
            )
        )

    return BenchmarkDataset(
        name=name,
        description=description,
        questions=tuple(questions),
    )


@dataclass(frozen=True)
class QuestionEvalResult:
    id: str
    question: str
    difficulty: Difficulty
    tags: tuple[str, ...]
    ordered: bool
    unanswerable: bool
    outcome: EvalOutcome
    predicted_sql: str | None
    oracle_sql: str | None
    refused: bool
    refusal_reason: str | None
    error_kind: QueryErrorKind | None
    error_message: str | None
    predicted_row_count: int | None
    oracle_row_count: int | None
    latency_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "question": self.question,
            "difficulty": self.difficulty,
            "tags": list(self.tags),
            "ordered": self.ordered,
            "unanswerable": self.unanswerable,
            "outcome": self.outcome,
            "predicted_sql": self.predicted_sql,
            "oracle_sql": self.oracle_sql,
            "refused": self.refused,
            "refusal_reason": self.refusal_reason,
            "error_kind": self.error_kind,
            "error_message": self.error_message,
            "predicted_row_count": self.predicted_row_count,
            "oracle_row_count": self.oracle_row_count,
            "latency_ms": self.latency_ms,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
        }


@dataclass(frozen=True)
class EvalConfig:
    mode: str
    model: str
    with_glossary: bool
    seed_profile: str
    git_revision: str
    benchmark_name: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "mode": self.mode,
            "model": self.model,
            "with_glossary": self.with_glossary,
            "seed_profile": self.seed_profile,
            "git_revision": self.git_revision,
            "benchmark_name": self.benchmark_name,
        }


@dataclass(frozen=True)
class TagStats:
    total: int
    exact_match_count: int
    exact_match_rate: float
    outcome_counts: dict[EvalOutcome, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "total": self.total,
            "exact_match_count": self.exact_match_count,
            "exact_match_rate": self.exact_match_rate,
            "outcome_counts": dict(self.outcome_counts),
        }


@dataclass(frozen=True)
class EvalSummary:
    total_questions: int
    exact_match_count: int
    exact_match_rate: float
    outcome_counts: dict[EvalOutcome, int]
    tag_breakdown: dict[str, TagStats]
    total_latency_ms: float
    avg_latency_ms: float
    total_prompt_tokens: int | None
    total_completion_tokens: int | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_questions": self.total_questions,
            "exact_match_count": self.exact_match_count,
            "exact_match_rate": self.exact_match_rate,
            "outcome_counts": dict(self.outcome_counts),
            "tag_breakdown": {
                tag: stats.to_dict() for tag, stats in self.tag_breakdown.items()
            },
            "total_latency_ms": self.total_latency_ms,
            "avg_latency_ms": self.avg_latency_ms,
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
        }


@dataclass(frozen=True)
class EvalReport:
    schema_version: int
    timestamp_utc: str
    config: EvalConfig
    summary: EvalSummary
    results: tuple[QuestionEvalResult, ...]
    report_path: Path | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "timestamp_utc": self.timestamp_utc,
            "config": self.config.to_dict(),
            "summary": self.summary.to_dict(),
            "results": [res.to_dict() for res in self.results],
        }


def _slug(value: str) -> str:
    cleaned = _FILENAME_SAFE_RE.sub("_", value).strip("_")
    return cleaned or "run"


def save_eval_report(report: EvalReport, output_dir: Path = DEFAULT_OUTPUT_DIR) -> Path:
    """Persist an EvalReport as a collision-free timestamped JSON file."""
    output_dir.mkdir(parents=True, exist_ok=True)
    ts_slug = report.timestamp_utc.replace(":", "").replace("-", "")
    stem = f"eval_{ts_slug}_{_slug(report.config.mode)}_{_slug(report.config.seed_profile)}"
    serialized = json.dumps(report.to_dict(), indent=2, ensure_ascii=False) + "\n"

    suffix = 0
    while True:
        filename = f"{stem}.json" if suffix == 0 else f"{stem}_{suffix}.json"
        candidate = output_dir / filename
        try:
            with candidate.open("x", encoding="utf-8") as fh:
                fh.write(serialized)
            return candidate
        except FileExistsError:
            suffix += 1


def _require_str(mapping: dict[str, Any], key: str, context: str) -> str:
    val = mapping.get(key)
    if not isinstance(val, str):
        raise ValueError(f"{context}: field {key!r} must be a string.")
    return val


def _require_opt_str(mapping: dict[str, Any], key: str, context: str) -> str | None:
    val = mapping.get(key)
    if val is not None and not isinstance(val, str):
        raise ValueError(f"{context}: field {key!r} must be a string or null.")
    return val


def _require_bool(mapping: dict[str, Any], key: str, context: str) -> bool:
    val = mapping.get(key)
    if not isinstance(val, bool):
        raise ValueError(f"{context}: field {key!r} must be a boolean.")
    return val


def _require_int(mapping: dict[str, Any], key: str, context: str) -> int:
    val = mapping.get(key)
    if not isinstance(val, int) or isinstance(val, bool):
        raise ValueError(f"{context}: field {key!r} must be an integer.")
    return val


def _require_opt_int(mapping: dict[str, Any], key: str, context: str) -> int | None:
    val = mapping.get(key)
    if val is not None and (not isinstance(val, int) or isinstance(val, bool)):
        raise ValueError(f"{context}: field {key!r} must be an integer or null.")
    return val


def _require_number(mapping: dict[str, Any], key: str, context: str) -> float:
    val = mapping.get(key)
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        raise ValueError(f"{context}: field {key!r} must be a number.")
    return float(val)


def _parse_outcome_counts(raw: Any, context: str) -> dict[EvalOutcome, int]:
    if not isinstance(raw, dict):
        raise ValueError(f"{context}: 'outcome_counts' must be a JSON object.")
    return {
        outcome: _require_int(raw, outcome, f"{context}.outcome_counts")
        for outcome in ALL_EVAL_OUTCOMES
    }


def _parse_tag_breakdown(raw: Any, context: str) -> dict[str, TagStats]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"{context}: 'tag_breakdown' must be a JSON object.")
    parsed: dict[str, TagStats] = {}
    for tag, item in raw.items():
        if not isinstance(tag, str) or not isinstance(item, dict):
            raise ValueError(f"{context}.tag_breakdown: invalid entry for {tag!r}.")
        tag_ctx = f"{context}.tag_breakdown[{tag!r}]"
        parsed[tag] = TagStats(
            total=_require_int(item, "total", tag_ctx),
            exact_match_count=_require_int(item, "exact_match_count", tag_ctx),
            exact_match_rate=_require_number(item, "exact_match_rate", tag_ctx),
            outcome_counts=_parse_outcome_counts(item.get("outcome_counts"), tag_ctx),
        )
    return parsed


def load_eval_report(path: Path) -> EvalReport:
    """Load and validate a persisted JSON evaluation report."""
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Unable to read eval report {path}: {exc}") from exc

    try:
        payload = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Invalid JSON in eval report {path}: {exc}") from exc

    ctx = f"Eval report {path}"
    if not isinstance(payload, dict):
        raise ValueError(f"{ctx} must contain a JSON object.")

    schema_version = _require_int(payload, "schema_version", ctx)
    if schema_version != EVAL_REPORT_SCHEMA_VERSION:
        raise ValueError(
            f"{ctx}: unsupported schema_version {schema_version!r} "
            f"(expected {EVAL_REPORT_SCHEMA_VERSION})."
        )
    timestamp_utc = _require_str(payload, "timestamp_utc", ctx)

    raw_cfg = payload.get("config")
    if not isinstance(raw_cfg, dict):
        raise ValueError(f"{ctx}: 'config' must be a JSON object.")
    cfg_ctx = f"{ctx}.config"
    config = EvalConfig(
        mode=_require_str(raw_cfg, "mode", cfg_ctx),
        model=_require_str(raw_cfg, "model", cfg_ctx),
        with_glossary=_require_bool(raw_cfg, "with_glossary", cfg_ctx),
        seed_profile=_require_str(raw_cfg, "seed_profile", cfg_ctx),
        git_revision=_require_str(raw_cfg, "git_revision", cfg_ctx),
        benchmark_name=_require_str(raw_cfg, "benchmark_name", cfg_ctx),
    )

    raw_summary = payload.get("summary")
    if not isinstance(raw_summary, dict):
        raise ValueError(f"{ctx}: 'summary' must be a JSON object.")
    sum_ctx = f"{ctx}.summary"
    summary = EvalSummary(
        total_questions=_require_int(raw_summary, "total_questions", sum_ctx),
        exact_match_count=_require_int(raw_summary, "exact_match_count", sum_ctx),
        exact_match_rate=_require_number(raw_summary, "exact_match_rate", sum_ctx),
        outcome_counts=_parse_outcome_counts(raw_summary.get("outcome_counts"), sum_ctx),
        tag_breakdown=_parse_tag_breakdown(raw_summary.get("tag_breakdown"), sum_ctx),
        total_latency_ms=_require_number(raw_summary, "total_latency_ms", sum_ctx),
        avg_latency_ms=_require_number(raw_summary, "avg_latency_ms", sum_ctx),
        total_prompt_tokens=_require_opt_int(raw_summary, "total_prompt_tokens", sum_ctx),
        total_completion_tokens=_require_opt_int(
            raw_summary, "total_completion_tokens", sum_ctx
        ),
    )

    raw_results = payload.get("results")
    if not isinstance(raw_results, list) or not raw_results:
        raise ValueError(f"{ctx}: 'results' must be a non-empty list.")

    results: list[QuestionEvalResult] = []
    seen_ids: set[str] = set()
    for idx, item in enumerate(raw_results):
        item_ctx = f"{ctx}.results[{idx}]"
        if not isinstance(item, dict):
            raise ValueError(f"{item_ctx} must be a JSON object.")
        qid = _require_str(item, "id", item_ctx)
        if not qid.strip():
            raise ValueError(f"{item_ctx}: 'id' must not be empty.")
        if qid in seen_ids:
            raise ValueError(f"{ctx}: duplicate question id {qid!r} in results.")
        seen_ids.add(qid)

        outcome = _require_str(item, "outcome", item_ctx)
        if outcome not in _VALID_OUTCOMES:
            raise ValueError(f"{item_ctx}: invalid outcome {outcome!r}.")

        difficulty = _require_str(item, "difficulty", item_ctx)
        if difficulty not in _VALID_DIFFICULTIES:
            raise ValueError(f"{item_ctx}: invalid difficulty {difficulty!r}.")

        error_kind = _require_opt_str(item, "error_kind", item_ctx)
        if error_kind is not None and error_kind not in _VALID_ERROR_KINDS:
            raise ValueError(f"{item_ctx}: invalid error_kind {error_kind!r}.")

        raw_tags = item.get("tags", [])
        if not isinstance(raw_tags, list) or not all(isinstance(t, str) for t in raw_tags):
            raise ValueError(f"{item_ctx}: 'tags' must be a list of strings.")

        results.append(
            QuestionEvalResult(
                id=qid,
                question=_require_str(item, "question", item_ctx),
                difficulty=cast(Difficulty, difficulty),
                tags=tuple(raw_tags),
                ordered=_require_bool(item, "ordered", item_ctx),
                unanswerable=_require_bool(item, "unanswerable", item_ctx),
                outcome=cast(EvalOutcome, outcome),
                predicted_sql=_require_opt_str(item, "predicted_sql", item_ctx),
                oracle_sql=_require_opt_str(item, "oracle_sql", item_ctx),
                refused=_require_bool(item, "refused", item_ctx),
                refusal_reason=_require_opt_str(item, "refusal_reason", item_ctx),
                error_kind=cast(QueryErrorKind | None, error_kind),
                error_message=_require_opt_str(item, "error_message", item_ctx),
                predicted_row_count=_require_opt_int(item, "predicted_row_count", item_ctx),
                oracle_row_count=_require_opt_int(item, "oracle_row_count", item_ctx),
                latency_ms=_require_number(item, "latency_ms", item_ctx),
                prompt_tokens=_require_opt_int(item, "prompt_tokens", item_ctx),
                completion_tokens=_require_opt_int(item, "completion_tokens", item_ctx),
            )
        )

    if summary.total_questions != len(results):
        raise ValueError(
            f"{ctx}: summary.total_questions ({summary.total_questions}) "
            f"does not match results length ({len(results)})."
        )
    actual_counts = _count_outcomes(results)
    if summary.outcome_counts != actual_counts:
        raise ValueError(
            f"{ctx}: summary.outcome_counts does not match outcomes in results."
        )
    if summary.exact_match_count != actual_counts["exact_match"]:
        raise ValueError(
            f"{ctx}: summary.exact_match_count ({summary.exact_match_count}) "
            f"does not match exact_match count in results ({actual_counts['exact_match']})."
        )

    return EvalReport(
        schema_version=schema_version,
        timestamp_utc=timestamp_utc,
        config=config,
        summary=summary,
        results=tuple(results),
        report_path=path,
    )


def _classify_outcome(
    question: BenchmarkQuestion,
    ask_result: AskResult,
    oracle_rows: tuple[tuple[Any, ...], ...] | None,
) -> EvalOutcome:
    if question.unanswerable:
        if ask_result.refused:
            return "exact_match"
        if ask_result.error_kind == "safety_violation":
            return "safety_violation"
        return "unanswerable_hallucination"

    if ask_result.refused:
        return "false_refusal"
    if not ask_result.ok:
        if ask_result.error_kind == "safety_violation":
            return "safety_violation"
        return "syntax_or_runtime_error"

    assert oracle_rows is not None
    if results_equal(ask_result.rows, oracle_rows, ordered=question.ordered):
        return "exact_match"
    if len(ask_result.rows) == 0:
        return "empty_result"
    return "wrong_result"


def _detect_git_revision() -> str:
    env = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=Path(__file__).resolve().parent,
            capture_output=True,
            text=True,
            check=False,
            env=env,
            timeout=5,
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    rev = proc.stdout.strip()
    return rev if proc.returncode == 0 and rev else "unknown"


def _sum_optional_ints(values: Sequence[int | None]) -> int | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _count_outcomes(results: Sequence[QuestionEvalResult]) -> dict[EvalOutcome, int]:
    counts: dict[EvalOutcome, int] = {outcome: 0 for outcome in ALL_EVAL_OUTCOMES}
    for res in results:
        counts[res.outcome] += 1
    return counts


def _compute_tag_breakdown(
    results: Sequence[QuestionEvalResult],
) -> dict[str, TagStats]:
    grouped: dict[str, list[QuestionEvalResult]] = {}
    for res in results:
        for tag in set(res.tags):
            grouped.setdefault(tag, []).append(res)

    breakdown: dict[str, TagStats] = {}
    for tag in sorted(grouped):
        tag_results = grouped[tag]
        tag_counts = _count_outcomes(tag_results)
        total = len(tag_results)
        exact = tag_counts["exact_match"]
        breakdown[tag] = TagStats(
            total=total,
            exact_match_count=exact,
            exact_match_rate=exact / total,
            outcome_counts=tag_counts,
        )
    return breakdown


def run_eval(
    questions: Sequence[BenchmarkQuestion],
    *,
    executor: DatabaseExecutor,
    runner: QuestionRunner,
    mode: str = "baseline",
    model: str | None = None,
    with_glossary: bool = False,
    seed_profile: str = "small",
    benchmark_name: str = "custom",
    git_revision: str | None = None,
    output_dir: Path | None = None,
) -> EvalReport:
    """Evaluate a benchmark against PostgreSQL Oracles and classify into the error taxonomy."""
    if not questions:
        raise ValueError("Benchmark questions must not be empty.")

    seen_ids: set[str] = set()
    for q in questions:
        if q.id in seen_ids:
            raise ValueError(f"Duplicate benchmark question id: {q.id!r}")
        seen_ids.add(q.id)

    results: list[QuestionEvalResult] = []
    detected_model = model

    for q in questions:
        oracle_rows: tuple[tuple[Any, ...], ...] | None = None
        if not q.unanswerable:
            assert q.oracle_sql is not None
            oracle_outcome = executor.execute_readonly(q.oracle_sql)
            if not oracle_outcome.ok:
                raise OracleExecutionError(
                    f"Oracle failed for question {q.id!r} "
                    f"({oracle_outcome.error_kind}): {oracle_outcome.error_message}"
                )
            oracle_rows = oracle_outcome.rows

        ask_result = runner(q.question)
        if detected_model is None:
            detected_model = ask_result.model

        outcome = _classify_outcome(q, ask_result, oracle_rows)
        results.append(
            QuestionEvalResult(
                id=q.id,
                question=q.question,
                difficulty=q.difficulty,
                tags=q.tags,
                ordered=q.ordered,
                unanswerable=q.unanswerable,
                outcome=outcome,
                predicted_sql=ask_result.sql,
                oracle_sql=q.oracle_sql,
                refused=ask_result.refused,
                refusal_reason=ask_result.refusal_reason,
                error_kind=ask_result.error_kind,
                error_message=ask_result.error_message,
                predicted_row_count=(
                    len(ask_result.rows) if ask_result.ok and not ask_result.refused else None
                ),
                oracle_row_count=len(oracle_rows) if oracle_rows is not None else None,
                latency_ms=ask_result.latency_ms,
                prompt_tokens=ask_result.prompt_tokens,
                completion_tokens=ask_result.completion_tokens,
            )
        )

    outcome_counts = _count_outcomes(results)

    total = len(results)
    exact_count = outcome_counts["exact_match"]
    total_latency = sum(res.latency_ms for res in results)
    summary = EvalSummary(
        total_questions=total,
        exact_match_count=exact_count,
        exact_match_rate=exact_count / total,
        outcome_counts=outcome_counts,
        tag_breakdown=_compute_tag_breakdown(results),
        total_latency_ms=total_latency,
        avg_latency_ms=total_latency / total,
        total_prompt_tokens=_sum_optional_ints([res.prompt_tokens for res in results]),
        total_completion_tokens=_sum_optional_ints(
            [res.completion_tokens for res in results]
        ),
    )

    config = EvalConfig(
        mode=mode,
        model=detected_model or "unknown",
        with_glossary=with_glossary,
        seed_profile=seed_profile,
        git_revision=git_revision if git_revision is not None else _detect_git_revision(),
        benchmark_name=benchmark_name,
    )

    timestamp_utc = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    report = EvalReport(
        schema_version=EVAL_REPORT_SCHEMA_VERSION,
        timestamp_utc=timestamp_utc,
        config=config,
        summary=summary,
        results=tuple(results),
    )
    if output_dir is not None:
        saved_path = save_eval_report(report, output_dir=output_dir)
        return replace(report, report_path=saved_path)
    return report
