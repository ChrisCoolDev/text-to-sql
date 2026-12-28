"""Question orchestrator seam (Seam 2): baseline one-shot and pure-Python agent Text-to-SQL."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal, get_args

from text_to_sql.db import (
    MAX_SAMPLE_ROWS,
    DatabaseExecutor,
    QueryErrorKind,
    QueryOutcome,
    TableSchema,
)
from text_to_sql.glossary import load_business_glossary
from text_to_sql.llm import LLMClient, LLMMessage, ToolCall, ToolDefinition

AskMode = Literal["baseline", "agent"]
SUPPORTED_MODES: tuple[AskMode, ...] = get_args(AskMode)
MAX_AGENT_TURNS = 6
AGENT_EXECUTE_SQL_PREVIEW_LIMIT = 50

_FENCED_SQL_RE = re.compile(
    r"```(?:[a-zA-Z0-9_-]+)?[ \t]*\r?\n(.*?)\s*```",
    re.DOTALL,
)
_INLINE_FENCED_SQL_RE = re.compile(
    r"```(?:sql|postgresql|postgres|pgsql)?\s+(.*?)\s*```",
    re.DOTALL | re.IGNORECASE,
)
_REFUSAL_RE = re.compile(r"^REFUSAL\s*:\s*(.*)$", re.IGNORECASE | re.DOTALL)
_LEADING_SQL_COMMENT_RE = re.compile(
    r"^(?:\s*(?:--[^\n]*(?:\n|$)|/\*.*?\*/\s*))+",
    re.DOTALL,
)
_SQL_START_RE = re.compile(
    r"^\(*\s*(?:"
    r"SELECT|WITH|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|TRUNCATE|"
    r"VALUES|EXPLAIN|COPY|GRANT|REVOKE|CALL|BEGIN|COMMIT|ROLLBACK|"
    r"DO\s+\$|SET\s+(?:LOCAL|SESSION|TRANSACTION|ROLE|CONSTRAINTS|SEARCH_PATH|STATEMENT_TIMEOUT)"
    r")\b",
    re.IGNORECASE,
)

AGENT_TOOLS: tuple[ToolDefinition, ...] = (
    ToolDefinition(
        name="list_tables",
        description=(
            "List all tables accessible under the read-only PostgreSQL role "
            "along with their estimated row counts."
        ),
        parameters={
            "type": "object",
            "properties": {},
            "required": [],
        },
    ),
    ToolDefinition(
        name="describe_table",
        description=(
            "Inspect authorized columns (names, PostgreSQL types, nullability), "
            "foreign keys, and indexes for a single table."
        ),
        parameters={
            "type": "object",
            "properties": {
                "table_name": {
                    "type": "string",
                    "description": "Name of the PostgreSQL table in the public schema.",
                }
            },
            "required": ["table_name"],
        },
    ),
    ToolDefinition(
        name="sample_rows",
        description=(
            f"Fetch up to {MAX_SAMPLE_ROWS} sample rows from an authorized table "
            "using an explicit authorized column list (never SELECT *)."
        ),
        parameters={
            "type": "object",
            "properties": {
                "table_name": {
                    "type": "string",
                    "description": "Name of the PostgreSQL table to sample.",
                },
                "limit": {
                    "type": "integer",
                    "description": f"Number of sample rows to fetch (1 to {MAX_SAMPLE_ROWS}).",
                },
            },
            "required": ["table_name"],
        },
    ),
    ToolDefinition(
        name="execute_sql",
        description=(
            "Execute a single read-only PostgreSQL SELECT/WITH query under the read-only role. "
            f"Returns up to {AGENT_EXECUTE_SQL_PREVIEW_LIMIT} preview rows or the exact PostgreSQL error."
        ),
        parameters={
            "type": "object",
            "properties": {
                "sql": {
                    "type": "string",
                    "description": "Single read-only PostgreSQL SQL query to execute.",
                }
            },
            "required": ["sql"],
        },
    ),
)


@dataclass(frozen=True)
class TraceStep:
    kind: Literal["llm_call", "tool_call", "sql_execution"]
    detail: str
    latency_ms: float
    ok: bool
    turn: int | None = None
    tool_name: str | None = None
    sql: str | None = None


@dataclass(frozen=True)
class AskResult:
    ok: bool
    question: str
    mode: AskMode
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
    with_glossary: bool = False


_ToolExecOutput = tuple[dict[str, Any], TraceStep, tuple[str, QueryOutcome] | None]
_ToolHandler = Callable[[dict[str, Any], DatabaseExecutor, int], _ToolExecOutput]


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


def _glossary_prompt_block(with_glossary: bool) -> str:
    if not with_glossary:
        return ""
    glossary_text = load_business_glossary()
    return f"\n\nRègles métier du glossaire (à respecter strictement) :\n{glossary_text}"


def _build_baseline_messages(
    question: str,
    schema_text: str,
    *,
    with_glossary: bool,
) -> tuple[LLMMessage, ...]:
    glossary_block = _glossary_prompt_block(with_glossary)
    system_prompt = (
        "Tu es un assistant PostgreSQL Text-to-SQL strictement lecture seule.\n"
        "Génère UNE seule requête SQL PostgreSQL (SELECT ou WITH ... SELECT) utilisant "
        "uniquement les tables et colonnes listées dans le schéma autorisé ci-dessous.\n"
        "N'utilise pas SELECT * sur des tables à colonnes restreintes ; liste les colonnes explicitement.\n"
        "Réponds UNIQUEMENT par la requête SQL (avec ou sans bloc ```sql```), sans explication.\n"
        "Si la question demande une information absente ou interdite par le schéma autorisé, "
        "réponds uniquement sur une ligne au format : REFUSAL: <raison courte>.\n\n"
        f"Schéma PostgreSQL autorisé :\n{schema_text}"
        f"{glossary_block}"
    )
    return (
        LLMMessage(role="system", content=system_prompt),
        LLMMessage(role="user", content=question),
    )


def _build_agent_messages(
    question: str,
    *,
    with_glossary: bool,
) -> list[LLMMessage]:
    glossary_block = _glossary_prompt_block(with_glossary)
    system_prompt = (
        "Tu es un agent PostgreSQL Text-to-SQL strictement lecture seule.\n"
        f"Tu disposes d'au plus {MAX_AGENT_TURNS} tours et de 4 outils pour explorer la base "
        "(`list_tables`, `describe_table`, `sample_rows`, `execute_sql`).\n"
        "Procédure recommandée :\n"
        "1. Inspecte les tables et colonnes autorisées avant d'écrire ta requête.\n"
        "2. N'utilise jamais SELECT * sur des tables à colonnes restreintes ; liste les colonnes explicitement.\n"
        "3. Valide ta requête avec `execute_sql` ; si PostgreSQL renvoie une erreur, corrige ta requête au tour suivant.\n"
        "4. Quand la requête validée répond correctement à la question, termine en répondant "
        "UNIQUEMENT par cette requête SQL finale (avec ou sans bloc ```sql```).\n"
        "5. Si la question porte sur une donnée absente du schéma ou interdite au rôle lecture seule, "
        "termine immédiatement en répondant sur une ligne au format : REFUSAL: <raison courte>."
        f"{glossary_block}"
    )
    return [
        LLMMessage(role="system", content=system_prompt),
        LLMMessage(role="user", content=question),
    ]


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


def _normalize_sql(sql_text: str) -> str:
    return sql_text.strip().rstrip(";").strip()


def _looks_like_sql_statement(text: str) -> bool:
    without_comments = _LEADING_SQL_COMMENT_RE.sub("", text).lstrip()
    return _SQL_START_RE.match(without_comments) is not None


def _json_safe(value: Any) -> Any:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return str(value)


def _sum_optional_tokens(values: Sequence[int | None]) -> int | None:
    present = [v for v in values if v is not None]
    return sum(present) if present else None


def _make_sql_trace_step(
    sql_text: str,
    outcome: QueryOutcome,
    *,
    turn: int,
    tool_name: str | None = None,
    preview_limit: int | None = None,
) -> TraceStep:
    if outcome.ok:
        truncated = preview_limit is not None and len(outcome.rows) > preview_limit
        detail = f"rows={len(outcome.rows)}" + (
            f" (preview={preview_limit})" if truncated else ""
        )
    else:
        detail = f"error={outcome.error_kind}: {outcome.error_message}"
    return TraceStep(
        kind="sql_execution",
        detail=detail,
        latency_ms=outcome.latency_ms,
        ok=outcome.ok,
        turn=turn,
        tool_name=tool_name,
        sql=sql_text,
    )


def _invalid_tool_args(tool_name: str, message: str, *, turn: int) -> _ToolExecOutput:
    payload: dict[str, Any] = {"ok": False, "error_message": message}
    step = TraceStep(
        kind="tool_call",
        detail=f"{tool_name} -> invalid arguments",
        latency_ms=0.0,
        ok=False,
        turn=turn,
        tool_name=tool_name,
    )
    return payload, step, None


def _require_table_name(
    args: dict[str, Any],
    tool_name: str,
    *,
    turn: int,
) -> tuple[str | None, _ToolExecOutput | None]:
    raw = args.get("table_name")
    if not isinstance(raw, str) or not raw.strip():
        return None, _invalid_tool_args(
            tool_name,
            "Missing or invalid 'table_name' argument.",
            turn=turn,
        )
    return raw.strip(), None


def _tool_list_tables(
    _args: dict[str, Any],
    executor: DatabaseExecutor,
    turn: int,
) -> _ToolExecOutput:
    started = time.perf_counter()
    tables = executor.list_authorized_tables()
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    payload: dict[str, Any] = {
        "ok": True,
        "tables": [
            {"name": tbl.name, "estimated_rows": tbl.estimated_rows}
            for tbl in tables
        ],
    }
    step = TraceStep(
        kind="tool_call",
        detail=f"list_tables -> {len(tables)} tables",
        latency_ms=elapsed_ms,
        ok=True,
        turn=turn,
        tool_name="list_tables",
    )
    return payload, step, None


def _tool_describe_table(
    args: dict[str, Any],
    executor: DatabaseExecutor,
    turn: int,
) -> _ToolExecOutput:
    table_name, err = _require_table_name(args, "describe_table", turn=turn)
    if err is not None or table_name is None:
        assert err is not None
        return err

    started = time.perf_counter()
    schema = executor.describe_authorized_table(table_name)
    elapsed_ms = (time.perf_counter() - started) * 1000.0
    if schema is None:
        payload: dict[str, Any] = {
            "ok": False,
            "error_message": (
                f"Table {table_name!r} is not accessible or does not exist "
                "in the authorized schema."
            ),
        }
        step = TraceStep(
            kind="tool_call",
            detail=f"describe_table({table_name}) -> not accessible",
            latency_ms=elapsed_ms,
            ok=False,
            turn=turn,
            tool_name="describe_table",
        )
        return payload, step, None

    payload = {
        "ok": True,
        "table": schema.name,
        "columns": [
            {"name": c.name, "type": c.data_type, "nullable": c.nullable}
            for c in schema.columns
        ],
        "foreign_keys": [
            {
                "column": fk.column,
                "ref_table": fk.ref_table,
                "ref_column": fk.ref_column,
            }
            for fk in schema.foreign_keys
        ],
        "indexes": [
            {
                "name": idx.name,
                "columns": list(idx.columns),
                "unique": idx.unique,
                "primary": idx.primary,
            }
            for idx in schema.indexes
        ],
    }
    step = TraceStep(
        kind="tool_call",
        detail=(
            f"describe_table({schema.name}) -> "
            f"{len(schema.columns)} cols, {len(schema.foreign_keys)} fks, {len(schema.indexes)} idx"
        ),
        latency_ms=elapsed_ms,
        ok=True,
        turn=turn,
        tool_name="describe_table",
    )
    return payload, step, None


def _tool_sample_rows(
    args: dict[str, Any],
    executor: DatabaseExecutor,
    turn: int,
) -> _ToolExecOutput:
    table_name, err = _require_table_name(args, "sample_rows", turn=turn)
    if err is not None or table_name is None:
        assert err is not None
        return err

    raw_limit = args.get("limit", MAX_SAMPLE_ROWS)
    limit_int = (
        raw_limit
        if isinstance(raw_limit, int) and not isinstance(raw_limit, bool)
        else MAX_SAMPLE_ROWS
    )
    sample_outcome = executor.sample_authorized_rows(table_name, limit=limit_int)
    if not sample_outcome.ok:
        payload: dict[str, Any] = {
            "ok": False,
            "error_kind": sample_outcome.error_kind,
            "error_message": sample_outcome.error_message,
        }
        step = TraceStep(
            kind="tool_call",
            detail=f"sample_rows({table_name}) -> error={sample_outcome.error_kind}",
            latency_ms=sample_outcome.latency_ms,
            ok=False,
            turn=turn,
            tool_name="sample_rows",
        )
        return payload, step, None

    payload = {
        "ok": True,
        "table": table_name,
        "columns": list(sample_outcome.columns),
        "row_count": len(sample_outcome.rows),
        "rows": [[_json_safe(cell) for cell in row] for row in sample_outcome.rows],
    }
    step = TraceStep(
        kind="tool_call",
        detail=f"sample_rows({table_name}) -> {len(sample_outcome.rows)} rows",
        latency_ms=sample_outcome.latency_ms,
        ok=True,
        turn=turn,
        tool_name="sample_rows",
    )
    return payload, step, None


def _tool_execute_sql(
    args: dict[str, Any],
    executor: DatabaseExecutor,
    turn: int,
) -> _ToolExecOutput:
    raw_sql = args.get("sql")
    if not isinstance(raw_sql, str) or not raw_sql.strip():
        payload: dict[str, Any] = {
            "ok": False,
            "error_kind": "syntax_or_runtime_error",
            "error_message": "Missing or empty 'sql' argument.",
        }
        step = TraceStep(
            kind="sql_execution",
            detail="execute_sql -> empty sql argument",
            latency_ms=0.0,
            ok=False,
            turn=turn,
            tool_name="execute_sql",
        )
        return payload, step, None

    sql_text = raw_sql.strip()
    outcome = executor.execute_readonly(sql_text)
    step = _make_sql_trace_step(
        sql_text,
        outcome,
        turn=turn,
        tool_name="execute_sql",
        preview_limit=AGENT_EXECUTE_SQL_PREVIEW_LIMIT,
    )
    if not outcome.ok:
        payload = {
            "ok": False,
            "error_kind": outcome.error_kind,
            "pgcode": outcome.pgcode,
            "error_message": outcome.error_message,
        }
        return payload, step, (sql_text, outcome)

    preview_rows = outcome.rows[:AGENT_EXECUTE_SQL_PREVIEW_LIMIT]
    payload = {
        "ok": True,
        "columns": list(outcome.columns),
        "row_count": len(outcome.rows),
        "truncated": len(outcome.rows) > AGENT_EXECUTE_SQL_PREVIEW_LIMIT,
        "rows": [[_json_safe(cell) for cell in row] for row in preview_rows],
    }
    return payload, step, (sql_text, outcome)


_TOOL_HANDLERS: dict[str, _ToolHandler] = {
    "list_tables": _tool_list_tables,
    "describe_table": _tool_describe_table,
    "sample_rows": _tool_sample_rows,
    "execute_sql": _tool_execute_sql,
}


def _dispatch_agent_tool(
    tool_call: ToolCall,
    *,
    executor: DatabaseExecutor,
    turn: int,
) -> _ToolExecOutput:
    handler = _TOOL_HANDLERS.get(tool_call.name)
    if handler is None:
        payload: dict[str, Any] = {"ok": False, "error_message": f"Unknown tool: {tool_call.name!r}"}
        step = TraceStep(
            kind="tool_call",
            detail=f"unknown tool {tool_call.name!r}",
            latency_ms=0.0,
            ok=False,
            turn=turn,
            tool_name=tool_call.name,
        )
        return payload, step, None
    return handler(tool_call.arguments, executor, turn)


def _run_baseline(
    question: str,
    *,
    executor: DatabaseExecutor,
    llm: LLMClient,
    with_glossary: bool,
    started: float,
) -> AskResult:
    schema_tables = executor.introspect_authorized_schema()
    schema_text = format_schema_for_prompt(schema_tables)
    messages = _build_baseline_messages(
        question,
        schema_text,
        with_glossary=with_glossary,
    )

    llm_response = llm.generate(messages, temperature=0.0)
    trace: list[TraceStep] = [
        TraceStep(
            kind="llm_call",
            detail=f"model={llm_response.model}",
            latency_ms=llm_response.latency_ms,
            ok=True,
            turn=1,
        )
    ]

    def _finish(
        *,
        ok: bool,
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
            mode="baseline",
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
            with_glossary=with_glossary,
        )

    sql_query, refusal_reason = _parse_llm_output(llm_response.text)
    if refusal_reason is not None:
        return _finish(ok=True, refused=True, refusal_reason=refusal_reason)

    if not sql_query:
        return _finish(
            ok=False,
            error_kind="syntax_or_runtime_error",
            error_message="LLM returned an empty SQL response.",
        )

    outcome = executor.execute_readonly(sql_query)
    trace.append(_make_sql_trace_step(sql_query, outcome, turn=1))
    return _finish(
        ok=outcome.ok,
        sql=sql_query,
        columns=outcome.columns,
        rows=outcome.rows,
        error_kind=outcome.error_kind,
        error_message=outcome.error_message,
    )


def _run_agent(
    question: str,
    *,
    executor: DatabaseExecutor,
    llm: LLMClient,
    with_glossary: bool,
    started: float,
) -> AskResult:
    messages = _build_agent_messages(question, with_glossary=with_glossary)
    trace: list[TraceStep] = []
    prompt_tokens_list: list[int | None] = []
    completion_tokens_list: list[int | None] = []
    model_name = "unknown"

    last_sql: str | None = None
    last_outcome: QueryOutcome | None = None
    last_successful_sql: str | None = None
    last_successful_outcome: QueryOutcome | None = None

    def _finish(
        *,
        ok: bool,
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
            mode="agent",
            model=model_name,
            sql=sql,
            refused=refused,
            refusal_reason=refusal_reason,
            columns=columns,
            rows=rows,
            error_kind=error_kind,
            error_message=error_message,
            trace=tuple(trace),
            latency_ms=(time.perf_counter() - started) * 1000.0,
            prompt_tokens=_sum_optional_tokens(prompt_tokens_list),
            completion_tokens=_sum_optional_tokens(completion_tokens_list),
            with_glossary=with_glossary,
        )

    for turn in range(1, MAX_AGENT_TURNS + 1):
        llm_response = llm.generate(messages, temperature=0.0, tools=AGENT_TOOLS)
        model_name = llm_response.model
        prompt_tokens_list.append(llm_response.prompt_tokens)
        completion_tokens_list.append(llm_response.completion_tokens)

        if llm_response.tool_calls:
            tool_names = ", ".join(tc.name for tc in llm_response.tool_calls)
            trace.append(
                TraceStep(
                    kind="llm_call",
                    detail=f"turn={turn}/{MAX_AGENT_TURNS} model={model_name} tools=[{tool_names}]",
                    latency_ms=llm_response.latency_ms,
                    ok=True,
                    turn=turn,
                )
            )
            messages.append(
                LLMMessage(
                    role="assistant",
                    content=llm_response.text,
                    tool_calls=llm_response.tool_calls,
                )
            )
            for tc in llm_response.tool_calls:
                payload, step, sql_exec = _dispatch_agent_tool(
                    tc,
                    executor=executor,
                    turn=turn,
                )
                trace.append(step)
                if sql_exec is not None:
                    executed_sql, executed_outcome = sql_exec
                    last_sql = executed_sql
                    last_outcome = executed_outcome
                    if executed_outcome.ok:
                        last_successful_sql = executed_sql
                        last_successful_outcome = executed_outcome
                messages.append(
                    LLMMessage(
                        role="tool",
                        content=json.dumps(payload, ensure_ascii=False),
                        tool_name=tc.name,
                        tool_call_id=tc.call_id,
                    )
                )
            continue

        trace.append(
            TraceStep(
                kind="llm_call",
                detail=f"turn={turn}/{MAX_AGENT_TURNS} model={model_name} final",
                latency_ms=llm_response.latency_ms,
                ok=True,
                turn=turn,
            )
        )

        candidate_sql, refusal_reason = _parse_llm_output(llm_response.text)
        if refusal_reason is not None:
            return _finish(ok=True, refused=True, refusal_reason=refusal_reason)

        is_sql = candidate_sql is not None and _looks_like_sql_statement(candidate_sql)
        matches_last_success = (
            candidate_sql is not None
            and last_successful_sql is not None
            and _normalize_sql(candidate_sql) == _normalize_sql(last_successful_sql)
        )
        can_reuse_latest_success = (
            last_successful_sql is not None
            and last_successful_outcome is not None
            and last_outcome is last_successful_outcome
            and not is_sql
        )
        if (
            last_successful_sql is not None
            and last_successful_outcome is not None
            and (matches_last_success or can_reuse_latest_success)
        ):
            return _finish(
                ok=True,
                sql=last_successful_sql,
                columns=last_successful_outcome.columns,
                rows=last_successful_outcome.rows,
            )

        if not is_sql and last_outcome is not None and not last_outcome.ok:
            return _finish(
                ok=False,
                sql=last_sql,
                error_kind=last_outcome.error_kind,
                error_message=last_outcome.error_message,
            )

        if not candidate_sql:
            return _finish(
                ok=False,
                error_kind="syntax_or_runtime_error",
                error_message="Agent returned an empty final response.",
            )

        final_outcome = executor.execute_readonly(candidate_sql)
        trace.append(_make_sql_trace_step(candidate_sql, final_outcome, turn=turn))
        return _finish(
            ok=final_outcome.ok,
            sql=candidate_sql,
            columns=final_outcome.columns,
            rows=final_outcome.rows,
            error_kind=final_outcome.error_kind,
            error_message=final_outcome.error_message,
        )

    # Turn budget exhausted without a final response
    error_kind: QueryErrorKind = "syntax_or_runtime_error"
    if (
        last_outcome is not None
        and not last_outcome.ok
        and last_outcome.error_kind == "safety_violation"
    ):
        error_kind = "safety_violation"

    budget_msg = (
        f"Agent exceeded maximum turn budget ({MAX_AGENT_TURNS} turns) "
        "without producing a final answer."
    )
    if last_outcome is not None and not last_outcome.ok and last_outcome.error_message:
        budget_msg = f"{budget_msg} Last SQL error: {last_outcome.error_message}"

    return _finish(
        ok=False,
        sql=last_sql,
        error_kind=error_kind,
        error_message=budget_msg,
    )


def ask(
    question: str,
    *,
    executor: DatabaseExecutor,
    llm: LLMClient,
    mode: AskMode = "baseline",
    with_glossary: bool = False,
) -> AskResult:
    """Answer a natural-language question by generating and executing read-only SQL."""
    if mode not in SUPPORTED_MODES:
        raise ValueError(f"Unsupported mode: {mode!r}")

    started = time.perf_counter()
    if mode == "baseline":
        return _run_baseline(
            question,
            executor=executor,
            llm=llm,
            with_glossary=with_glossary,
            started=started,
        )
    return _run_agent(
        question,
        executor=executor,
        llm=llm,
        with_glossary=with_glossary,
        started=started,
    )
