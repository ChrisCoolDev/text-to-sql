"""Question orchestrator seam (Seam 2): baseline one-shot Text-to-SQL."""

from __future__ import annotations

import re
import time
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from text_to_sql.db import DatabaseExecutor, QueryErrorKind, TableSchema
from text_to_sql.llm import LLMClient, LLMMessage, LLMResponse

_FENCED_SQL_RE = re.compile(
    r"```(?:[a-zA-Z0-9_-]+)?[ \t]*\r?\n(.*?)\s*```",
    re.DOTALL,
)
_INLINE_FENCED_SQL_RE = re.compile(
    r"```(?:sql|postgresql|postgres|pgsql)?\s+(.*?)\s*```",
    re.DOTALL | re.IGNORECASE,
)
_REFUSAL_RE = re.compile(r"^REFUSAL\s*:\s*(.*)$", re.IGNORECASE | re.DOTALL)


@dataclass(frozen=True)
class TraceStep:
    kind: Literal["llm_call", "sql_execution"]
    detail: str
    latency_ms: float
    ok: bool


@dataclass(frozen=True)
class AskResult:
    ok: bool
    question: str
    mode: Literal["baseline"]
    model: str
    sql: str | None
    refused: bool
    refusal_reason: str | None
    columns: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]
    error_kind: QueryErrorKind | None
    error_message: str | None
    trace: tuple[TraceStep, ...]
    latency_ms: float
    prompt_tokens: int | None
    completion_tokens: int | None


def format_schema_for_prompt(tables: Sequence[TableSchema]) -> str:
    """Format authorized tables, columns, and foreign keys for an LLM prompt."""
    lines: list[str] = []
    for table in tables:
        lines.append(f"TABLE {table.name}:")
        for col in table.columns:
            null_flag = "NULL" if col.nullable else "NOT NULL"
            lines.append(f"  - {col.name}: {col.data_type} ({null_flag})")
        for fk in table.foreign_keys:
            lines.append(
                f"  FK: {table.name}.{fk.column} -> {fk.ref_table}.{fk.ref_column}"
            )
    return "\n".join(lines)


def _build_baseline_messages(question: str, schema_text: str) -> tuple[LLMMessage, ...]:
    system_prompt = (
        "Tu es un assistant PostgreSQL Text-to-SQL strictement lecture seule.\n"
        "Génère UNE seule requête SQL PostgreSQL (SELECT ou WITH ... SELECT) utilisant "
        "uniquement les tables et colonnes listées dans le schéma autorisé ci-dessous.\n"
        "N'utilise pas SELECT * sur des tables à colonnes restreintes ; liste les colonnes explicitement.\n"
        "Réponds UNIQUEMENT par la requête SQL (avec ou sans bloc ```sql```), sans explication.\n"
        "Si la question demande une information absente ou interdite par le schéma autorisé, "
        "réponds uniquement sur une ligne au format : REFUSAL: <raison courte>.\n\n"
        f"Schéma PostgreSQL autorisé :\n{schema_text}"
    )
    return (
        LLMMessage(role="system", content=system_prompt),
        LLMMessage(role="user", content=question),
    )


def _parse_llm_output(raw_text: str) -> tuple[str | None, str | None]:
    stripped = raw_text.strip()
    if not stripped:
        return None, None

    refusal_match = _REFUSAL_RE.match(stripped)
    if refusal_match:
        reason = refusal_match.group(1).strip() or "Question impossible sur le schéma autorisé."
        return None, reason

    fenced_match = _FENCED_SQL_RE.search(stripped) or _INLINE_FENCED_SQL_RE.search(stripped)
    if fenced_match:
        return fenced_match.group(1).strip(), None

    return stripped, None


def _build_result(
    *,
    ok: bool,
    question: str,
    mode: Literal["baseline"],
    llm_response: LLMResponse,
    trace: Sequence[TraceStep],
    started: float,
    sql: str | None = None,
    refused: bool = False,
    refusal_reason: str | None = None,
    columns: tuple[str, ...] = (),
    rows: tuple[tuple[Any, ...], ...] = (),
    error_kind: QueryErrorKind | None = None,
    error_message: str | None = None,
) -> AskResult:
    return AskResult(
        ok=ok,
        question=question,
        mode=mode,
        model=llm_response.model,
        sql=sql,
        refused=refused,
        refusal_reason=refusal_reason,
        columns=columns,
        rows=rows,
        error_kind=error_kind,
        error_message=error_message,
        trace=tuple(trace),
        latency_ms=(time.perf_counter() - started) * 1000.0,
        prompt_tokens=llm_response.prompt_tokens,
        completion_tokens=llm_response.completion_tokens,
    )


def ask(
    question: str,
    *,
    executor: DatabaseExecutor,
    llm: LLMClient,
    mode: Literal["baseline"] = "baseline",
) -> AskResult:
    """Answer a natural-language question by generating and executing read-only SQL."""
    if mode != "baseline":
        raise ValueError(f"Unsupported mode: {mode!r}")

    started = time.perf_counter()
    schema_tables = executor.introspect_authorized_schema()
    schema_text = format_schema_for_prompt(schema_tables)
    messages = _build_baseline_messages(question, schema_text)

    llm_response = llm.generate(messages, temperature=0.0)
    trace: list[TraceStep] = [
        TraceStep(
            kind="llm_call",
            detail=f"model={llm_response.model}",
            latency_ms=llm_response.latency_ms,
            ok=True,
        )
    ]

    sql_query, refusal_reason = _parse_llm_output(llm_response.text)
    if refusal_reason is not None:
        return _build_result(
            ok=True,
            question=question,
            mode=mode,
            llm_response=llm_response,
            trace=trace,
            started=started,
            refused=True,
            refusal_reason=refusal_reason,
        )

    if not sql_query:
        return _build_result(
            ok=False,
            question=question,
            mode=mode,
            llm_response=llm_response,
            trace=trace,
            started=started,
            error_kind="syntax_or_runtime_error",
            error_message="LLM returned an empty SQL response.",
        )

    outcome = executor.execute_readonly(sql_query)
    trace.append(
        TraceStep(
            kind="sql_execution",
            detail=(
                f"rows={len(outcome.rows)}"
                if outcome.ok
                else f"error={outcome.error_kind}: {outcome.error_message}"
            ),
            latency_ms=outcome.latency_ms,
            ok=outcome.ok,
        )
    )

    return _build_result(
        ok=outcome.ok,
        question=question,
        mode=mode,
        llm_response=llm_response,
        trace=trace,
        started=started,
        sql=sql_query,
        columns=outcome.columns,
        rows=outcome.rows,
        error_kind=outcome.error_kind,
        error_message=outcome.error_message,
    )
