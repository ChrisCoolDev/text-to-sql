"""Shared domain-trap and data-integrity assertions at Seam 1 for small and large profiles."""

from __future__ import annotations

from decimal import Decimal

from text_to_sql.comparator import results_equal
from text_to_sql.db import DatabaseExecutor
from text_to_sql.evaluation import BenchmarkDataset


def assert_domain_traps_and_invariants(executor: DatabaseExecutor) -> None:
    """Verify all glossary business traps and relational invariants through the read-only seam."""
    # 1. All 6 membership tiers matching GLOSSARY.md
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

    # 2. Active members, inactive members, admins, and 1:1 profiles
    roles = executor.execute_readonly(
        """
        SELECT role, is_active, COUNT(*)
        FROM users
        GROUP BY role, is_active
        ORDER BY role, is_active
        """
    )
    assert roles.ok
    role_map = {(row[0], row[1]): int(row[2]) for row in roles.rows}
    assert role_map[("member", True)] > 0
    assert role_map[("member", False)] > 0
    assert role_map[("admin", True)] > 0

    profile_counts = executor.execute_readonly(
        "SELECT (SELECT COUNT(*) FROM users), (SELECT COUNT(*) FROM profiles)"
    )
    assert profile_counts.ok
    assert profile_counts.rows[0][0] == profile_counts.rows[0][1]

    # 3. Projects: categories, multi-currency, all 6 statuses, JSONB fallback (no 'fr' -> 'en')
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

    project_statuses = executor.execute_readonly(
        "SELECT DISTINCT status FROM projects ORDER BY status"
    )
    assert project_statuses.ok
    assert [row[0] for row in project_statuses.rows] == [
        "cancelled",
        "closed",
        "completed",
        "draft",
        "funded",
        "open",
    ]

    missing_fr_projects = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM projects
        WHERE NOT (title ? 'fr') AND (title ? 'en')
        """
    )
    assert missing_fr_projects.ok
    assert int(missing_fr_projects.rows[0][0]) >= 1

    # 4. Investments: 4 statuses, 3 currencies, non-investor members, no silent refunds,
    # no draft/cancelled completed investments, and controlled current_amount desync trap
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

    inv_currencies = executor.execute_readonly(
        "SELECT DISTINCT currency FROM investments ORDER BY currency"
    )
    assert inv_currencies.ok
    assert [row[0] for row in inv_currencies.rows] == ["CAD", "EUR", "USD"]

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
    assert int(non_investor_members.rows[0][0]) >= 1

    silent_refunds = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM investments
        WHERE status = 'completed' AND COALESCE(refunded_amount, 0) > 0
        """
    )
    assert silent_refunds.ok
    assert int(silent_refunds.rows[0][0]) == 0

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
    assert int(invalid_project_investments.rows[0][0]) == 0

    desynced = executor.execute_readonly(
        """
        SELECT p.id, p.status, p.current_amount, COALESCE(SUM(i.amount), 0) AS completed_sum
        FROM projects p
        LEFT JOIN investments i ON i.project_id = p.id AND i.status = 'completed'
        GROUP BY p.id, p.status, p.current_amount
        HAVING p.current_amount <> COALESCE(SUM(i.amount), 0)
        """
    )
    assert desynced.ok
    assert len(desynced.rows) >= 1
    assert isinstance(desynced.rows[0][3], Decimal)
    assert all(row[1] not in ("draft", "cancelled") for row in desynced.rows)

    non_investable_nonzero = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM projects
        WHERE status IN ('draft', 'cancelled') AND current_amount <> 0
        """
    )
    assert non_investable_nonzero.ok
    assert int(non_investable_nonzero.rows[0][0]) == 0

    # 5. Wallets, token ledger chronological consistency, and fiat transactions math/statuses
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
        int(v) for v in wallet_summary.rows[0]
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
    assert int(tx_math_errors.rows[0][0]) == 0

    # 6. Payout requests and user subscriptions traps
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
    assert int(rejected_with_reason.rows[0][0]) >= 1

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
    assert all(int(v) >= 1 for v in subs_coverage.rows[0])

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
    assert int(multi_sub_users.rows[0][0]) >= 1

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

    # 7. KYC documents, events, registrations, notifications, and audit logs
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

    kyc_divergence = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM kyc_documents d
        JOIN users u ON u.id = d.user_id
        WHERE u.kyc_status <> d.status
        """
    )
    assert kyc_divergence.ok
    assert int(kyc_divergence.rows[0][0]) >= 1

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
    assert int(event_missing_fr.rows[0][0]) >= 1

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
    assert int(event_reg_sync.rows[0][0]) == 0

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
    assert all(int(val) >= 1 for val in reg_stats.rows[0])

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
    assert all(int(val) >= 1 for val in supporting_counts.rows[0])

    # Polymorphic audit_logs.entity_id must reference existing target rows
    dangling_audit_refs = executor.execute_readonly(
        """
        SELECT COUNT(*)
        FROM audit_logs a
        WHERE (a.entity_type = 'App\\Models\\User' AND a.entity_id > (SELECT MAX(id) FROM users))
           OR (a.entity_type = 'App\\Models\\KycDocument' AND a.entity_id > (SELECT MAX(id) FROM kyc_documents))
           OR (a.entity_type = 'App\\Models\\Investment' AND a.entity_id > (SELECT MAX(id) FROM investments))
           OR (a.entity_type = 'App\\Models\\PayoutRequest' AND a.entity_id > (SELECT MAX(id) FROM payout_requests))
           OR (a.entity_type = 'App\\Models\\Project' AND a.entity_id > (SELECT MAX(id) FROM projects))
           OR (a.entity_type = 'App\\Models\\UserSubscription' AND a.entity_id > (SELECT MAX(id) FROM user_subscriptions))
        """
    )
    assert dangling_audit_refs.ok
    assert int(dangling_audit_refs.rows[0][0]) == 0


def assert_benchmark_oracles_valid(
    executor: DatabaseExecutor,
    benchmark: BenchmarkDataset,
    *,
    profile: str,
) -> dict[str, tuple[tuple[object, ...], ...]]:
    """Verify every answerable benchmark Oracle runs < 5s, returns non-empty rows, and fires traps."""
    oracle_rows_by_id: dict[str, tuple[tuple[object, ...], ...]] = {}
    for q in benchmark.questions:
        if q.unanswerable:
            continue
        assert q.oracle_sql is not None
        outcome = executor.execute_readonly(q.oracle_sql)
        assert outcome.ok, (
            f"Oracle {q.id} failed on {profile}: "
            f"{outcome.error_kind} {outcome.error_message}"
        )
        assert outcome.latency_ms < 5000.0, (
            f"Oracle {q.id} exceeded 5s on {profile}: {outcome.latency_ms:.1f}ms"
        )
        assert len(outcome.rows) > 0, f"Oracle {q.id} returned 0 rows on {profile}"
        oracle_rows_by_id[q.id] = outcome.rows

    # Trap effectiveness on both small and large:
    # 1. q22 denormalized trap: using projects.current_amount instead of SUM(investments) must NOT match
    if "q22_top5_funded_projects_cad_by_completed_investments" in oracle_rows_by_id:
        naive_q22 = executor.execute_readonly(
            """
            SELECT id, COALESCE(title->>'fr', title->>'en'), current_amount
            FROM projects
            WHERE currency = 'CAD'
            ORDER BY current_amount DESC, id ASC
            LIMIT 5
            """
        )
        assert naive_q22.ok
        assert not results_equal(
            naive_q22.rows,
            oracle_rows_by_id["q22_top5_funded_projects_cad_by_completed_investments"],
            ordered=True,
        ), f"q22 denormalized trap did not diverge from projects.current_amount on {profile}"

    # 2. q10 mixed JSONB fallback trap: neither plain ->>'fr' nor plain ->>'en' may match
    if "q10_upcoming_events_multilingual_titles" in oracle_rows_by_id:
        for naive_sql, label in (
            (
                "SELECT id, currency, title->>'fr' FROM events WHERE status = 'upcoming'",
                "plain fr",
            ),
            (
                "SELECT id, currency, title->>'en' FROM events WHERE status = 'upcoming'",
                "plain en",
            ),
        ):
            naive_q10 = executor.execute_readonly(naive_sql)
            assert naive_q10.ok
            assert not results_equal(
                naive_q10.rows,
                oracle_rows_by_id["q10_upcoming_events_multilingual_titles"],
                ordered=False,
            ), f"q10 JSONB fallback trap failed to reject {label} on {profile}"

    return oracle_rows_by_id
