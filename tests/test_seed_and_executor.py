"""Integration tests at Seam 1: seed determinism, 18-table domain coverage, and DatabaseExecutor."""

from __future__ import annotations

from decimal import Decimal

import pytest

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

    currencies = executor.execute_readonly(
        "SELECT DISTINCT currency FROM projects ORDER BY currency"
    )
    assert currencies.ok
    assert [row[0] for row in currencies.rows] == ["CAD", "EUR", "USD"]

    statuses = executor.execute_readonly(
        "SELECT DISTINCT status FROM projects ORDER BY status"
    )
    assert statuses.ok
    assert [row[0] for row in statuses.rows] == [
        "cancelled",
        "closed",
        "completed",
        "draft",
        "funded",
        "open",
    ]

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


def test_seed_small_covers_wallets_token_ledger_and_fiat_transactions(
    executor: DatabaseExecutor,
) -> None:
    wallet_summary = executor.execute_readonly(
        """
        SELECT
            (SELECT COUNT(*) FROM users),
            COUNT(*),
            COUNT(DISTINCT currency),
            COUNT(*) FILTER (WHERE is_locked = true),
            COUNT(*) FILTER (WHERE is_locked = false),
            COUNT(*) FILTER (WHERE balance > 0 AND token_balance > 0)
        FROM wallets
        """
    )
    assert wallet_summary.ok
    user_count, wallet_count, currency_count, locked, unlocked, both_positive = (
        wallet_summary.rows[0]
    )
    assert wallet_count == user_count
    assert currency_count == 3
    assert locked >= 1
    assert unlocked >= 1
    assert both_positive >= 1

    token_types = executor.execute_readonly(
        "SELECT DISTINCT type FROM token_transactions ORDER BY type"
    )
    assert token_types.ok
    assert [row[0] for row in token_types.rows] == ["credit", "debit"]

    # Running token ledger balance_after is non-negative, chronologically coherent,
    # and matches each user's latest wallet.token_balance.
    token_drift = executor.execute_readonly(
        """
        WITH ordered_ledger AS (
            SELECT
                user_id,
                type,
                amount,
                balance_after,
                COALESCE(
                    LAG(balance_after) OVER (PARTITION BY user_id ORDER BY created_at, id),
                    0
                ) AS prev_balance
            FROM token_transactions
        ),
        latest_ledger AS (
            SELECT DISTINCT ON (user_id) user_id, balance_after
            FROM token_transactions
            ORDER BY user_id, created_at DESC, id DESC
        )
        SELECT
            (SELECT COUNT(*) FROM ordered_ledger
             WHERE balance_after < 0
                OR balance_after <> prev_balance + CASE WHEN type = 'credit' THEN amount ELSE -amount END),
            (SELECT COUNT(*) FROM latest_ledger l
             JOIN wallets w ON w.user_id = l.user_id
             WHERE w.token_balance <> l.balance_after)
        """
    )
    assert token_drift.ok
    assert token_drift.rows[0] == (0, 0)

    tx_types = executor.execute_readonly(
        "SELECT DISTINCT type FROM transactions ORDER BY type"
    )
    assert tx_types.ok
    assert [row[0] for row in tx_types.rows] == ["deposit", "withdrawal"]

    tx_statuses = executor.execute_readonly(
        "SELECT DISTINCT status FROM transactions ORDER BY status"
    )
    assert tx_statuses.ok
    assert [row[0] for row in tx_statuses.rows] == [
        "completed",
        "failed",
        "pending",
        "processing",
        "refunded",
    ]

    tx_currencies = executor.execute_readonly(
        "SELECT DISTINCT currency FROM transactions ORDER BY currency"
    )
    assert tx_currencies.ok
    assert [row[0] for row in tx_currencies.rows] == ["CAD", "EUR", "USD"]

    tx_math_errors = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM transactions
        WHERE wallet_id IS NOT NULL
          AND status = 'completed'
          AND balance_after <> balance_before + CASE WHEN type = 'deposit' THEN amount ELSE -amount END
        """
    )
    assert tx_math_errors.ok
    assert tx_math_errors.rows[0][0] == 0


def test_seed_small_covers_payout_requests_and_subscriptions_traps(
    executor: DatabaseExecutor,
) -> None:
    payout_statuses = executor.execute_readonly(
        "SELECT DISTINCT status FROM payout_requests ORDER BY status"
    )
    assert payout_statuses.ok
    assert [row[0] for row in payout_statuses.rows] == [
        "approved",
        "paid",
        "pending",
        "rejected",
    ]

    rejected_with_reason = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM payout_requests
        WHERE status = 'rejected' AND rejection_reason IS NOT NULL AND processed_by IS NOT NULL
        """
    )
    assert rejected_with_reason.ok
    assert rejected_with_reason.rows[0][0] >= 1

    subs_coverage = executor.execute_readonly(
        """
        SELECT
            COUNT(*) FILTER (
                WHERE type = 'annual' AND is_active = true AND expires_at > TIMESTAMPTZ '2026-01-15 12:00:00+00'
            ) AS annual_active,
            COUNT(*) FILTER (
                WHERE type = 'annual' AND is_active = false AND expires_at < TIMESTAMPTZ '2026-01-15 12:00:00+00'
            ) AS annual_expired,
            COUNT(*) FILTER (
                WHERE type = 'lifetime' AND is_active = true AND expires_at IS NULL
            ) AS lifetime_active
        FROM user_subscriptions
        """
    )
    assert subs_coverage.ok
    annual_active, annual_expired, lifetime_active = subs_coverage.rows[0]
    assert annual_active >= 1
    assert annual_expired >= 1
    assert lifetime_active >= 1

    multi_sub_users = executor.execute_readonly(
        """
        SELECT COUNT(*) FROM (
            SELECT user_id
            FROM user_subscriptions
            GROUP BY user_id
            HAVING COUNT(*) >= 2
        ) s
        """
    )
    assert multi_sub_users.ok
    assert multi_sub_users.rows[0][0] >= 1

    # Active subscriptions must match users.status_id, and every lifetime member has a lifetime row
    sub_consistency = executor.execute_readonly(
        """
        SELECT
            (SELECT COUNT(*)
             FROM user_subscriptions s
             JOIN users u ON u.id = s.user_id
             WHERE s.is_active = true AND s.status_id <> u.status_id),
            (SELECT COUNT(*)
             FROM users u
             WHERE u.role = 'member'
               AND u.is_lifetime_member = true
               AND NOT EXISTS (
                   SELECT 1 FROM user_subscriptions s
                   WHERE s.user_id = u.id
                     AND s.type = 'lifetime'
                     AND s.is_active = true
               ))
        """
    )
    assert sub_consistency.ok
    assert sub_consistency.rows[0] == (0, 0)


def test_seed_small_covers_kyc_documents_and_events_and_supporting_tables(
    executor: DatabaseExecutor,
) -> None:
    user_kyc_statuses = executor.execute_readonly(
        "SELECT DISTINCT kyc_status FROM users ORDER BY kyc_status"
    )
    assert user_kyc_statuses.ok
    assert [row[0] for row in user_kyc_statuses.rows] == [
        "approved",
        "pending",
        "rejected",
        "submitted",
    ]

    kyc_statuses = executor.execute_readonly(
        "SELECT DISTINCT status FROM kyc_documents ORDER BY status"
    )
    assert kyc_statuses.ok
    assert [row[0] for row in kyc_statuses.rows] == ["approved", "pending", "rejected"]

    # Glossary trap: user-level kyc_status differs from at least one individual document status
    kyc_divergence = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM kyc_documents d
        JOIN users u ON u.id = d.user_id
        WHERE u.kyc_status <> d.status
        """
    )
    assert kyc_divergence.ok
    assert kyc_divergence.rows[0][0] >= 1

    event_statuses = executor.execute_readonly(
        "SELECT DISTINCT status FROM events ORDER BY status"
    )
    assert event_statuses.ok
    assert [row[0] for row in event_statuses.rows] == [
        "cancelled",
        "completed",
        "draft",
        "live",
        "upcoming",
    ]

    event_currencies = executor.execute_readonly(
        "SELECT DISTINCT currency FROM events ORDER BY currency"
    )
    assert event_currencies.ok
    assert [row[0] for row in event_currencies.rows] == ["CAD", "EUR", "USD"]

    event_missing_fr = executor.execute_readonly(
        "SELECT COUNT(*) FROM events WHERE NOT (title ? 'fr') AND (title ? 'en')"
    )
    assert event_missing_fr.ok
    assert event_missing_fr.rows[0][0] >= 1

    event_reg_sync = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM events e
        LEFT JOIN (
            SELECT event_id, COUNT(*) AS reg_count
            FROM event_registrations
            GROUP BY event_id
        ) r ON r.event_id = e.id
        WHERE e.current_participants <> COALESCE(r.reg_count, 0)
        """
    )
    assert event_reg_sync.ok
    assert event_reg_sync.rows[0][0] == 0

    event_chronology = executor.execute_readonly(
        """
        SELECT
            (SELECT COUNT(*)
             FROM events
             WHERE created_at > TIMESTAMPTZ '2026-01-15 12:00:00+00'),
            (SELECT COUNT(*)
             FROM event_registrations r
             JOIN events e ON e.id = r.event_id
             WHERE r.registered_at < e.created_at)
        """
    )
    assert event_chronology.ok
    assert event_chronology.rows[0] == (0, 0)

    reg_stats = executor.execute_readonly(
        """
        SELECT
            COUNT(*) FILTER (WHERE attended = true AND rating IS NOT NULL),
            COUNT(*) FILTER (WHERE attended = false),
            COUNT(*) FILTER (WHERE tokens_spent > 0),
            COUNT(*) FILTER (WHERE amount_spent > 0)
        FROM event_registrations
        """
    )
    assert reg_stats.ok
    assert all(val >= 1 for val in reg_stats.rows[0])

    supporting_counts = executor.execute_readonly(
        """
        SELECT
            (SELECT COUNT(*) FROM gamification_configs),
            (SELECT COUNT(*) FROM project_documents),
            (SELECT COUNT(*) FROM notifications WHERE read_at IS NULL),
            (SELECT COUNT(*) FROM notifications WHERE read_at IS NOT NULL),
            (SELECT COUNT(*) FROM audit_logs)
        """
    )
    assert supporting_counts.ok
    assert all(val >= 1 for val in supporting_counts.rows[0])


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
