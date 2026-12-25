"""Read-only PostgreSQL executor and schema introspection seam (Seam 1)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal

import psycopg
from psycopg import errors as pg_errors

from text_to_sql.config import DEFAULT_STATEMENT_TIMEOUT_MS

QueryErrorKind = Literal["safety_violation", "syntax_or_runtime_error"]

_SAFETY_EXCEPTIONS: tuple[type[psycopg.Error], ...] = (
    pg_errors.ReadOnlySqlTransaction,
    pg_errors.InsufficientPrivilege,
    pg_errors.QueryCanceled,
    pg_errors.ActiveSqlTransaction,
)

_MULTI_STATEMENT_ERROR_FRAGMENT = "cannot insert multiple commands into a prepared statement"


@dataclass(frozen=True)
class ColumnInfo:
    name: str
    data_type: str
    nullable: bool


@dataclass(frozen=True)
class ForeignKeyInfo:
    column: str
    ref_table: str
    ref_column: str


@dataclass(frozen=True)
class TableSchema:
    name: str
    columns: tuple[ColumnInfo, ...]
    foreign_keys: tuple[ForeignKeyInfo, ...]


@dataclass(frozen=True)
class QueryOutcome:
    ok: bool
    columns: tuple[str, ...] = ()
    rows: tuple[tuple[Any, ...], ...] = ()
    error_kind: QueryErrorKind | None = None
    error_message: str | None = None
    pgcode: str | None = None
    latency_ms: float = 0.0


def _classify_pg_error(exc: psycopg.Error) -> QueryErrorKind:
    if isinstance(exc, _SAFETY_EXCEPTIONS):
        return "safety_violation"
    if exc.sqlstate == "42601" and _MULTI_STATEMENT_ERROR_FRAGMENT in str(exc).lower():
        return "safety_violation"
    return "syntax_or_runtime_error"


class DatabaseExecutor:
    """Executes single-statement SQL queries under the PostgreSQL read-only role."""

    def __init__(
        self,
        *,
        readonly_dsn: str,
        statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS,
    ) -> None:
        if statement_timeout_ms <= 0:
            raise ValueError("statement_timeout_ms must be positive")
        self._readonly_dsn = readonly_dsn
        self._statement_timeout_ms = statement_timeout_ms

    def execute_readonly(self, sql_query: str) -> QueryOutcome:
        started = time.perf_counter()
        if not sql_query.strip():
            return QueryOutcome(
                ok=False,
                error_kind="syntax_or_runtime_error",
                error_message="Empty SQL query.",
                latency_ms=0.0,
            )

        with psycopg.connect(self._readonly_dsn, autocommit=False) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute(
                        "SELECT set_config('statement_timeout', %s, true)",
                        (f"{self._statement_timeout_ms}ms",),
                    )
                    # Pipeline forces PostgreSQL's extended query protocol (PQsendQueryParams),
                    # preventing multi-statement execution (e.g. "SET ...; SELECT ...") while
                    # preserving literal '%' characters in LIKE patterns.
                    with conn.pipeline():
                        cur.execute(sql_query)
                    if cur.description is None:
                        conn.rollback()
                        elapsed_ms = (time.perf_counter() - started) * 1000.0
                        return QueryOutcome(
                            ok=False,
                            error_kind="safety_violation",
                            error_message=(
                                "Statement produced no result set; only read-only "
                                "queries returning rows are allowed."
                            ),
                            latency_ms=elapsed_ms,
                        )
                    columns = tuple(desc.name for desc in cur.description)
                    rows = tuple(tuple(row) for row in cur.fetchall())
                conn.rollback()
            except psycopg.Error as exc:
                conn.rollback()
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                return QueryOutcome(
                    ok=False,
                    error_kind=_classify_pg_error(exc),
                    error_message=str(exc).strip(),
                    pgcode=exc.sqlstate,
                    latency_ms=elapsed_ms,
                )

        elapsed_ms = (time.perf_counter() - started) * 1000.0
        return QueryOutcome(
            ok=True,
            columns=columns,
            rows=rows,
            latency_ms=elapsed_ms,
        )

    def introspect_authorized_schema(self) -> tuple[TableSchema, ...]:
        """Return tables, columns, and foreign keys readable by the read-only role."""
        columns_sql = """
            SELECT
                c.relname AS table_name,
                a.attname AS column_name,
                pg_catalog.format_type(a.atttypid, a.atttypmod) AS data_type,
                NOT a.attnotnull AS is_nullable
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
            WHERE n.nspname = 'public'
              AND c.relkind = 'r'
              AND a.attnum > 0
              AND NOT a.attisdropped
              AND pg_catalog.has_column_privilege(current_user, c.oid, a.attnum, 'SELECT')
            ORDER BY c.relname, a.attnum
        """
        fks_sql = """
            SELECT
                src.relname AS table_name,
                src_col.attname AS column_name,
                ref.relname AS ref_table,
                ref_col.attname AS ref_column
            FROM pg_catalog.pg_constraint con
            JOIN pg_catalog.pg_class src ON src.oid = con.conrelid
            JOIN pg_catalog.pg_namespace src_ns ON src_ns.oid = src.relnamespace
            JOIN pg_catalog.pg_class ref ON ref.oid = con.confrelid
            JOIN pg_catalog.pg_attribute src_col
                ON src_col.attrelid = con.conrelid AND src_col.attnum = con.conkey[1]
            JOIN pg_catalog.pg_attribute ref_col
                ON ref_col.attrelid = con.confrelid AND ref_col.attnum = con.confkey[1]
            WHERE con.contype = 'f'
              AND src_ns.nspname = 'public'
              AND pg_catalog.has_column_privilege(current_user, src.oid, src_col.attnum, 'SELECT')
              AND pg_catalog.has_column_privilege(current_user, ref.oid, ref_col.attnum, 'SELECT')
            ORDER BY src.relname, src_col.attnum
        """

        cols_by_table: dict[str, list[ColumnInfo]] = {}
        fks_by_table: dict[str, list[ForeignKeyInfo]] = {}

        with psycopg.connect(self._readonly_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                cur.execute(columns_sql)
                for table_name, col_name, data_type, is_nullable in cur.fetchall():
                    cols_by_table.setdefault(table_name, []).append(
                        ColumnInfo(
                            name=col_name,
                            data_type=data_type,
                            nullable=bool(is_nullable),
                        )
                    )
                cur.execute(fks_sql)
                for table_name, col_name, ref_table, ref_col in cur.fetchall():
                    fks_by_table.setdefault(table_name, []).append(
                        ForeignKeyInfo(
                            column=col_name,
                            ref_table=ref_table,
                            ref_column=ref_col,
                        )
                    )
            conn.rollback()

        return tuple(
            TableSchema(
                name=table_name,
                columns=tuple(columns),
                foreign_keys=tuple(fks_by_table.get(table_name, ())),
            )
            for table_name, columns in cols_by_table.items()
        )
