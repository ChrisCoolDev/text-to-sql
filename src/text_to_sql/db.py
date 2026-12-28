"""Read-only PostgreSQL executor and schema introspection seam (Seam 1)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal

import psycopg
from psycopg import errors as pg_errors
from psycopg import sql as pg_sql

from text_to_sql.config import DEFAULT_STATEMENT_TIMEOUT_MS

QueryErrorKind = Literal["safety_violation", "syntax_or_runtime_error"]
MAX_SAMPLE_ROWS = 5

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
class IndexInfo:
    name: str
    columns: tuple[str, ...]
    unique: bool
    primary: bool


@dataclass(frozen=True)
class TableSummary:
    name: str
    estimated_rows: int


@dataclass(frozen=True)
class TableSchema:
    name: str
    columns: tuple[ColumnInfo, ...]
    foreign_keys: tuple[ForeignKeyInfo, ...]
    indexes: tuple[IndexInfo, ...] = ()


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

    def _introspect_tables(self, table_name: str | None = None) -> tuple[TableSchema, ...]:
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
              AND (%s::text IS NULL OR c.relname = %s)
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
              AND (%s::text IS NULL OR src.relname = %s)
            ORDER BY src.relname, src_col.attnum
        """
        indexes_sql = """
            SELECT
                tbl.relname AS table_name,
                idx.relname AS index_name,
                i.indisunique AS is_unique,
                i.indisprimary AS is_primary,
                array_agg(a.attname ORDER BY k.ord) AS column_names
            FROM pg_catalog.pg_index i
            JOIN pg_catalog.pg_class tbl ON tbl.oid = i.indrelid
            JOIN pg_catalog.pg_namespace n ON n.oid = tbl.relnamespace
            JOIN pg_catalog.pg_class idx ON idx.oid = i.indexrelid
            CROSS JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY AS k(attnum, ord)
            LEFT JOIN pg_catalog.pg_attribute a
                ON a.attrelid = tbl.oid AND a.attnum = k.attnum AND NOT a.attisdropped
            WHERE n.nspname = 'public'
              AND tbl.relkind = 'r'
              AND i.indisvalid
              AND i.indisready
              AND k.ord <= i.indnkeyatts
              AND (%s::text IS NULL OR tbl.relname = %s)
            GROUP BY tbl.oid, tbl.relname, idx.relname, i.indisunique, i.indisprimary
            HAVING bool_and(
                k.attnum > 0
                AND a.attname IS NOT NULL
                AND pg_catalog.has_column_privilege(current_user, tbl.oid, k.attnum, 'SELECT')
            )
            ORDER BY tbl.relname, i.indisprimary DESC, idx.relname
        """

        cols_by_table: dict[str, list[ColumnInfo]] = {}
        fks_by_table: dict[str, list[ForeignKeyInfo]] = {}
        indexes_by_table: dict[str, list[IndexInfo]] = {}
        params = (table_name, table_name)

        with psycopg.connect(self._readonly_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                cur.execute(columns_sql, params)
                for tbl_name, col_name, data_type, is_nullable in cur.fetchall():
                    cols_by_table.setdefault(tbl_name, []).append(
                        ColumnInfo(
                            name=col_name,
                            data_type=data_type,
                            nullable=bool(is_nullable),
                        )
                    )
                if cols_by_table:
                    cur.execute(fks_sql, params)
                    for tbl_name, col_name, ref_table, ref_col in cur.fetchall():
                        fks_by_table.setdefault(tbl_name, []).append(
                            ForeignKeyInfo(
                                column=col_name,
                                ref_table=ref_table,
                                ref_column=ref_col,
                            )
                        )
                    cur.execute(indexes_sql, params)
                    for (
                        tbl_name,
                        index_name,
                        is_unique,
                        is_primary,
                        col_names,
                    ) in cur.fetchall():
                        indexes_by_table.setdefault(tbl_name, []).append(
                            IndexInfo(
                                name=index_name,
                                columns=tuple(col_names),
                                unique=bool(is_unique),
                                primary=bool(is_primary),
                            )
                        )
            conn.rollback()

        return tuple(
            TableSchema(
                name=tbl_name,
                columns=tuple(columns),
                foreign_keys=tuple(fks_by_table.get(tbl_name, ())),
                indexes=tuple(indexes_by_table.get(tbl_name, ())),
            )
            for tbl_name, columns in cols_by_table.items()
        )

    def introspect_authorized_schema(self) -> tuple[TableSchema, ...]:
        """Return tables, columns, foreign keys, and indexes readable by the read-only role."""
        return self._introspect_tables(table_name=None)

    def list_authorized_tables(self) -> tuple[TableSummary, ...]:
        """Return authorized table names and estimated row counts from planner stats."""
        sql_query = """
            SELECT
                c.relname AS table_name,
                GREATEST(c.reltuples::bigint, 0) AS estimated_rows
            FROM pg_catalog.pg_class c
            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
            WHERE n.nspname = 'public'
              AND c.relkind = 'r'
              AND EXISTS (
                  SELECT 1
                  FROM pg_catalog.pg_attribute a
                  WHERE a.attrelid = c.oid
                    AND a.attnum > 0
                    AND NOT a.attisdropped
                    AND pg_catalog.has_column_privilege(current_user, c.oid, a.attnum, 'SELECT')
              )
            ORDER BY c.relname
        """
        with psycopg.connect(self._readonly_dsn, autocommit=False) as conn:
            with conn.cursor() as cur:
                cur.execute(sql_query)
                rows = cur.fetchall()
            conn.rollback()
        return tuple(
            TableSummary(name=table_name, estimated_rows=int(est_rows))
            for table_name, est_rows in rows
        )

    def describe_authorized_table(self, table_name: str) -> TableSchema | None:
        """Return authorized schema details for one table, or None if inaccessible/unknown."""
        tables = self._introspect_tables(table_name=table_name)
        return tables[0] if tables else None

    def sample_authorized_rows(
        self,
        table_name: str,
        *,
        limit: int = MAX_SAMPLE_ROWS,
    ) -> QueryOutcome:
        """Return up to MAX_SAMPLE_ROWS sample rows using an explicit authorized column list."""
        started = time.perf_counter()
        safe_limit = max(1, min(limit, MAX_SAMPLE_ROWS))

        with psycopg.connect(self._readonly_dsn, autocommit=False) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        SELECT a.attname
                        FROM pg_catalog.pg_class c
                        JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                        JOIN pg_catalog.pg_attribute a ON a.attrelid = c.oid
                        WHERE n.nspname = 'public'
                          AND c.relkind = 'r'
                          AND c.relname = %s
                          AND a.attnum > 0
                          AND NOT a.attisdropped
                          AND pg_catalog.has_column_privilege(current_user, c.oid, a.attnum, 'SELECT')
                        ORDER BY a.attnum
                        """,
                        (table_name,),
                    )
                    authorized_cols = [row[0] for row in cur.fetchall()]
                    if not authorized_cols:
                        cur.execute(
                            """
                            SELECT 1
                            FROM pg_catalog.pg_class c
                            JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace
                            WHERE n.nspname = 'public'
                              AND c.relkind = 'r'
                              AND c.relname = %s
                            """,
                            (table_name,),
                        )
                        table_exists = cur.fetchone() is not None
                        conn.rollback()
                        elapsed_ms = (time.perf_counter() - started) * 1000.0
                        if table_exists:
                            return QueryOutcome(
                                ok=False,
                                error_kind="safety_violation",
                                error_message=(
                                    f"Permission denied for table {table_name!r} "
                                    "under the read-only role."
                                ),
                                latency_ms=elapsed_ms,
                            )
                        return QueryOutcome(
                            ok=False,
                            error_kind="syntax_or_runtime_error",
                            error_message=f"Table {table_name!r} does not exist.",
                            latency_ms=elapsed_ms,
                        )

                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute(
                        "SELECT set_config('statement_timeout', %s, true)",
                        (f"{self._statement_timeout_ms}ms",),
                    )
                    col_identifiers = pg_sql.SQL(", ").join(
                        pg_sql.Identifier(col) for col in authorized_cols
                    )
                    sample_query = pg_sql.SQL("SELECT {} FROM {}.{} LIMIT {}").format(
                        col_identifiers,
                        pg_sql.Identifier("public"),
                        pg_sql.Identifier(table_name),
                        pg_sql.Literal(safe_limit),
                    )
                    with conn.pipeline():
                        cur.execute(sample_query)
                    columns = (
                        tuple(desc.name for desc in cur.description)
                        if cur.description is not None
                        else ()
                    )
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
