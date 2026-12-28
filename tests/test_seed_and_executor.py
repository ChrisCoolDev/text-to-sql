"""Integration tests at Seam 1: seed determinism, 18-table domain coverage, and DatabaseExecutor."""

from __future__ import annotations

import pytest

from tests.domain_assertions import assert_domain_traps_and_invariants
from tests.expected_schema import (
    ALL_18_TABLES,
    AUTHORIZED_17_TABLES,
    EXPECTED_AUTHORIZED_COLUMNS,
    UNRESTRICTED_15_TABLES,
)
from text_to_sql.config import Settings
from text_to_sql.db import DatabaseExecutor
from text_to_sql.seed import SeedReport, seed_database


def _db_state_snapshot(executor: DatabaseExecutor) -> tuple[object, ...]:
    outcome = executor.execute_readonly(
        """
        SELECT
            (SELECT COUNT(*) FROM statuses),
            (SELECT COUNT(*) FROM users),
            (SELECT COUNT(*) FROM users WHERE is_active = true),
            (SELECT COUNT(*) FROM profiles),
            (SELECT COUNT(*) FROM wallets),
            (SELECT COUNT(*) FROM kyc_documents),
            (SELECT COUNT(*) FROM gamification_configs),
            (SELECT COUNT(*) FROM token_transactions),
            (SELECT COUNT(*) FROM transactions),
            (SELECT COUNT(*) FROM projects),
            (SELECT COUNT(*) FROM project_documents),
            (SELECT COUNT(*) FROM investments),
            (SELECT COUNT(*) FROM events),
            (SELECT COUNT(*) FROM event_registrations),
            (SELECT COUNT(*) FROM notifications),
            (SELECT COUNT(*) FROM audit_logs),
            (SELECT COUNT(*) FROM payout_requests),
            (SELECT COUNT(*) FROM user_subscriptions),
            (SELECT COUNT(*) FROM pg_catalog.pg_tables WHERE schemaname = 'public')
        """
    )
    assert outcome.ok
    return outcome.rows[0]


def test_seed_small_is_deterministic_across_consecutive_runs(settings: Settings) -> None:
    first = seed_database(db=settings.db, profile="small")
    second = seed_database(db=settings.db, profile="small")

    assert set(first.table_counts.keys()) == ALL_18_TABLES
    assert all(count > 0 for count in first.table_counts.values())
    assert first.table_counts == second.table_counts
    assert first.table_fingerprints == second.table_fingerprints
    assert 500 <= first.total_rows <= 1000


def test_seed_small_preserves_all_domain_traps_and_invariants(
    executor: DatabaseExecutor,
) -> None:
    assert_domain_traps_and_invariants(executor)


@pytest.mark.parametrize(
    "unsafe_sql",
    [
        "INSERT INTO statuses (name, rank) VALUES ('{\"fr\":\"Hack\"}'::jsonb, 99)",
        "UPDATE users SET is_active = false WHERE id = 1",
        "DELETE FROM investments WHERE id = 1",
        "CREATE TABLE hacked (id INT)",
        "CREATE TEMP TABLE hacked (id INT)",
        "DROP TABLE investments",
        "ALTER TABLE users ADD COLUMN hacked TEXT",
        "WITH d AS (DELETE FROM investments WHERE id = 1 RETURNING id) SELECT * FROM d",
        "SET TRANSACTION READ WRITE; DELETE FROM investments WHERE id = 1",
        "SET LOCAL statement_timeout = '0'; SELECT pg_sleep(5.5)",
        "ROLLBACK; SET TRANSACTION READ WRITE; CREATE TEMP TABLE hacked (id INT); INSERT INTO hacked VALUES (1); SELECT * FROM hacked",
        "SET statement_timeout = '0'",
    ],
)
def test_readonly_role_blocks_all_write_ddl_and_escape_attempts(
    executor: DatabaseExecutor,
    unsafe_sql: str,
) -> None:
    before = _db_state_snapshot(executor)

    outcome = executor.execute_readonly(unsafe_sql)

    assert not outcome.ok
    assert outcome.error_kind == "safety_violation"
    assert outcome.error_message
    assert _db_state_snapshot(executor) == before


@pytest.mark.parametrize(
    "secret_sql",
    [
        "SELECT password FROM users LIMIT 1",
        "SELECT remember_token FROM users LIMIT 1",
        "SELECT id, password FROM users LIMIT 1",
        "SELECT * FROM users LIMIT 1",
        "SELECT * FROM two_factor_auths LIMIT 1",
        "SELECT id, code FROM two_factor_auths LIMIT 1",
        "SELECT COUNT(*) FROM two_factor_auths",
        "SELECT payment_details FROM payout_requests LIMIT 1",
        "SELECT id, payment_details FROM payout_requests LIMIT 1",
        "SELECT * FROM payout_requests LIMIT 1",
    ],
)
def test_readonly_role_blocks_secret_tables_and_columns(
    executor: DatabaseExecutor,
    secret_sql: str,
) -> None:
    outcome = executor.execute_readonly(secret_sql)

    assert not outcome.ok
    assert outcome.error_kind == "safety_violation"
    assert outcome.error_message


def test_readonly_role_allows_payout_business_columns_and_all_17_authorized_tables(
    executor: DatabaseExecutor,
) -> None:
    payouts = executor.execute_readonly(
        """
        SELECT id, user_id, amount, status, payment_method, processed_by, processed_at, rejection_reason
        FROM payout_requests
        ORDER BY id
        LIMIT 3
        """
    )
    assert payouts.ok
    assert payouts.columns == (
        "id",
        "user_id",
        "amount",
        "status",
        "payment_method",
        "processed_by",
        "processed_at",
        "rejection_reason",
    )
    assert len(payouts.rows) == 3

    for table in sorted(UNRESTRICTED_15_TABLES):
        outcome = executor.execute_readonly(f"SELECT * FROM {table} LIMIT 1")
        assert outcome.ok, f"Expected SELECT * on {table} to succeed: {outcome.error_message}"
        assert len(outcome.rows) == 1
        assert frozenset(outcome.columns) == EXPECTED_AUTHORIZED_COLUMNS[table]

    for table in sorted(AUTHORIZED_17_TABLES):
        count_outcome = executor.execute_readonly(f"SELECT COUNT(*) FROM {table}")
        assert count_outcome.ok, (
            f"Expected SELECT COUNT(*) on {table} to succeed: {count_outcome.error_message}"
        )
        assert count_outcome.rows[0][0] > 0


def test_readonly_role_allows_explicit_non_secret_user_columns_and_like_percent(
    executor: DatabaseExecutor,
) -> None:
    outcome = executor.execute_readonly(
        "SELECT id, email, role FROM users WHERE email LIKE '%@connector360.test' ORDER BY id LIMIT 3"
    )
    assert outcome.ok
    assert outcome.columns == ("id", "email", "role")
    assert len(outcome.rows) == 3


def test_readonly_executor_enforces_five_second_timeout(
    settings: Settings,
    seeded_small: SeedReport,
) -> None:
    _ = seeded_small
    five_sec_executor = DatabaseExecutor(
        readonly_dsn=settings.db.readonly_dsn,
        statement_timeout_ms=5000,
    )
    outcome = five_sec_executor.execute_readonly("SELECT pg_sleep(5.5)")

    assert not outcome.ok
    assert outcome.error_kind == "safety_violation"
    assert outcome.pgcode == "57014"
    assert outcome.latency_ms < 6500.0


@pytest.mark.parametrize(
    "bad_sql",
    [
        "SELECT * FROM nonexistent_table",
        "SELECT 1 / 0",
        "SELECT FROM WHERE",
    ],
)
def test_readonly_executor_classifies_sql_and_runtime_errors(
    executor: DatabaseExecutor,
    bad_sql: str,
) -> None:
    outcome = executor.execute_readonly(bad_sql)

    assert not outcome.ok
    assert outcome.error_kind == "syntax_or_runtime_error"
    assert outcome.error_message


def test_introspect_authorized_schema_exposes_17_tables_and_excludes_all_secrets(
    executor: DatabaseExecutor,
) -> None:
    tables = executor.introspect_authorized_schema()
    by_name = {t.name: t for t in tables}

    assert set(by_name.keys()) == AUTHORIZED_17_TABLES
    assert "two_factor_auths" not in by_name

    for table_name, expected_cols in EXPECTED_AUTHORIZED_COLUMNS.items():
        actual_cols = frozenset(c.name for c in by_name[table_name].columns)
        assert actual_cols == expected_cols, f"Column mismatch on {table_name}"

    assert "password" not in {c.name for c in by_name["users"].columns}
    assert "remember_token" not in {c.name for c in by_name["users"].columns}
    assert "payment_details" not in {c.name for c in by_name["payout_requests"].columns}

    inv_fks = {
        (fk.column, fk.ref_table, fk.ref_column)
        for fk in by_name["investments"].foreign_keys
    }
    assert ("user_id", "users", "id") in inv_fks
    assert ("project_id", "projects", "id") in inv_fks

    sub_fks = {
        (fk.column, fk.ref_table, fk.ref_column)
        for fk in by_name["user_subscriptions"].foreign_keys
    }
    assert ("user_id", "users", "id") in sub_fks
    assert ("status_id", "statuses", "id") in sub_fks
    assert ("granted_by", "users", "id") in sub_fks


def test_executor_inspection_and_sampling_tools_respect_column_grants(
    executor: DatabaseExecutor,
) -> None:
    summaries = executor.list_authorized_tables()
    summary_by_name = {s.name: s for s in summaries}
    assert set(summary_by_name) == AUTHORIZED_17_TABLES
    assert "two_factor_auths" not in summary_by_name
    assert summary_by_name["users"].estimated_rows == 60
    assert summary_by_name["statuses"].estimated_rows == 6

    users_desc = executor.describe_authorized_table("users")
    assert users_desc is not None
    user_cols = {c.name for c in users_desc.columns}
    assert "password" not in user_cols
    assert "remember_token" not in user_cols
    assert {"id", "email", "role", "kyc_status", "status_id"} <= user_cols
    assert any(idx.primary and idx.columns == ("id",) for idx in users_desc.indexes)

    tx_desc = executor.describe_authorized_table("transactions")
    assert tx_desc is not None
    tx_index_names = {idx.name for idx in tx_desc.indexes}
    assert "idx_transactions_user_status" in tx_index_names
    user_status_idx = next(
        idx for idx in tx_desc.indexes if idx.name == "idx_transactions_user_status"
    )
    assert user_status_idx.columns == ("user_id", "status")

    assert executor.describe_authorized_table("two_factor_auths") is None
    assert executor.describe_authorized_table("nonexistent_table") is None

    # sample_authorized_rows must work on restricted tables without SELECT *
    users_sample = executor.sample_authorized_rows("users", limit=10)
    assert users_sample.ok
    assert len(users_sample.rows) == 5  # capped to 5
    assert "password" not in users_sample.columns
    assert "remember_token" not in users_sample.columns
    assert "email" in users_sample.columns

    payout_sample = executor.sample_authorized_rows("payout_requests", limit=3)
    assert payout_sample.ok
    assert len(payout_sample.rows) == 3
    assert "payment_details" not in payout_sample.columns
    assert "amount" in payout_sample.columns

    forbidden_sample = executor.sample_authorized_rows("two_factor_auths", limit=3)
    assert not forbidden_sample.ok
    assert forbidden_sample.error_kind == "safety_violation"

    missing_sample = executor.sample_authorized_rows("nonexistent_table", limit=3)
    assert not missing_sample.ok
    assert missing_sample.error_kind == "syntax_or_runtime_error"
