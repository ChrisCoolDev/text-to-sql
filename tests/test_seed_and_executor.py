"""Integration tests at Seam 1: seed determinism, 5-table domain coverage, and DatabaseExecutor."""

from __future__ import annotations

from decimal import Decimal

import pytest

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
            (SELECT COUNT(*) FROM projects),
            (SELECT COUNT(*) FROM investments),
            (SELECT COUNT(*) FROM pg_catalog.pg_tables WHERE schemaname = 'public')
        """
    )
    assert outcome.ok
    return outcome.rows[0]


def test_seed_small_is_deterministic_across_consecutive_runs(settings: Settings) -> None:
    first = seed_database(db=settings.db, profile="small")
    second = seed_database(db=settings.db, profile="small")

    assert set(first.table_counts.keys()) == {
        "statuses",
        "users",
        "profiles",
        "projects",
        "investments",
    }
    assert first.table_counts == second.table_counts
    assert first.table_fingerprints == second.table_fingerprints
    assert 400 <= first.total_rows <= 600


def test_seed_small_populates_all_six_membership_tiers_matching_glossary(
    executor: DatabaseExecutor,
) -> None:
    tiers = executor.execute_readonly(
        """
        SELECT rank, name->>'fr', name->>'en', is_lifetime
        FROM statuses
        ORDER BY rank
        """
    )
    assert tiers.ok
    assert [row[1] for row in tiers.rows] == [
        "Bronze",
        "Argent",
        "Or",
        "Platine",
        "Lifetime Or",
        "Lifetime Platine",
    ]
    assert sum(1 for row in tiers.rows if row[3] is True) == 2


def test_seed_small_distinguishes_active_members_inactive_members_admins_and_profiles(
    executor: DatabaseExecutor,
) -> None:
    roles = executor.execute_readonly(
        """
        SELECT role, is_active, COUNT(*)
        FROM users
        GROUP BY role, is_active
        ORDER BY role, is_active
        """
    )
    assert roles.ok
    role_map = {(row[0], row[1]): row[2] for row in roles.rows}
    assert role_map[("member", True)] > 0
    assert role_map[("member", False)] > 0
    assert role_map[("admin", True)] > 0

    profile_counts = executor.execute_readonly(
        "SELECT (SELECT COUNT(*) FROM users), (SELECT COUNT(*) FROM profiles)"
    )
    assert profile_counts.ok
    assert profile_counts.rows[0][0] == profile_counts.rows[0][1]


def test_seed_small_covers_project_categories_currencies_and_jsonb_fallback(
    executor: DatabaseExecutor,
) -> None:
    categories = executor.execute_readonly(
        "SELECT DISTINCT category FROM projects ORDER BY category"
    )
    assert categories.ok
    assert [row[0] for row in categories.rows] == ["business", "real_estate", "startup"]

    missing_fr = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM projects
        WHERE NOT (title ? 'fr') AND (title ? 'en')
        """
    )
    assert missing_fr.ok
    assert missing_fr.rows[0][0] >= 1


def test_seed_small_covers_investment_statuses_currencies_and_domain_invariants(
    executor: DatabaseExecutor,
) -> None:
    inv_statuses = executor.execute_readonly(
        "SELECT DISTINCT status FROM investments ORDER BY status"
    )
    assert inv_statuses.ok
    assert [row[0] for row in inv_statuses.rows] == [
        "cancelled",
        "completed",
        "pending",
        "refunded",
    ]

    currencies = executor.execute_readonly(
        "SELECT DISTINCT currency FROM investments ORDER BY currency"
    )
    assert currencies.ok
    assert [row[0] for row in currencies.rows] == ["CAD", "EUR", "USD"]

    non_investor_members = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM users u
        WHERE u.role = 'member'
          AND NOT EXISTS (
              SELECT 1 FROM investments i
              WHERE i.user_id = u.id AND i.status = 'completed'
          )
        """
    )
    assert non_investor_members.ok
    assert non_investor_members.rows[0][0] >= 1

    silent_refunds = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM investments
        WHERE status = 'completed' AND COALESCE(refunded_amount, 0) > 0
        """
    )
    assert silent_refunds.ok
    assert silent_refunds.rows[0][0] == 0

    invalid_project_investments = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM investments i
        JOIN projects p ON p.id = i.project_id
        WHERE p.status = 'draft'
           OR (p.status = 'cancelled' AND i.status = 'completed')
        """
    )
    assert invalid_project_investments.ok
    assert invalid_project_investments.rows[0][0] == 0


def test_seed_small_includes_desynchronized_project_current_amount_trap(
    executor: DatabaseExecutor,
) -> None:
    desynced = executor.execute_readonly(
        """
        SELECT p.id, p.current_amount, COALESCE(SUM(i.amount), 0) AS completed_sum
        FROM projects p
        LEFT JOIN investments i ON i.project_id = p.id AND i.status = 'completed'
        GROUP BY p.id, p.current_amount
        HAVING p.current_amount <> COALESCE(SUM(i.amount), 0)
        """
    )
    assert desynced.ok
    assert len(desynced.rows) >= 1
    assert isinstance(desynced.rows[0][2], Decimal)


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
    ],
)
def test_readonly_role_blocks_secret_columns(
    executor: DatabaseExecutor,
    secret_sql: str,
) -> None:
    outcome = executor.execute_readonly(secret_sql)

    assert not outcome.ok
    assert outcome.error_kind == "safety_violation"
    assert outcome.error_message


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


def test_introspect_authorized_schema_excludes_secret_columns(
    executor: DatabaseExecutor,
) -> None:
    tables = executor.introspect_authorized_schema()
    by_name = {t.name: t for t in tables}

    assert set(by_name.keys()) == {
        "statuses",
        "users",
        "profiles",
        "projects",
        "investments",
    }

    user_cols = {c.name for c in by_name["users"].columns}
    assert "email" in user_cols
    assert "role" in user_cols
    assert "is_active" in user_cols
    assert "password" not in user_cols
    assert "remember_token" not in user_cols

    inv_fks = {
        (fk.column, fk.ref_table, fk.ref_column)
        for fk in by_name["investments"].foreign_keys
    }
    assert ("user_id", "users", "id") in inv_fks
    assert ("project_id", "projects", "id") in inv_fks
