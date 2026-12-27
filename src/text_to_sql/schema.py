"""PostgreSQL DDL and column-level read-only permissions for all 18 domain tables."""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg import sql

from text_to_sql.config import DEFAULT_STATEMENT_TIMEOUT_MS

# All 18 connector360 business tables in topological (dependency) order.
# Laravel technical tables (cache, jobs, failed_jobs, personal_access_tokens,
# email_verifications, password_reset_tokens, activity_log) are intentionally excluded.
ALL_TABLES: tuple[str, ...] = (
    "statuses",
    "users",
    "profiles",
    "wallets",
    "kyc_documents",
    "gamification_configs",
    "token_transactions",
    "transactions",
    "projects",
    "project_documents",
    "investments",
    "events",
    "event_registrations",
    "notifications",
    "two_factor_auths",
    "audit_logs",
    "payout_requests",
    "user_subscriptions",
)

# Single source of truth for columns readable by the read-only role (ADR 0002).
# Secret exclusions:
#   - two_factor_auths (entire table excluded)
#   - users.password, users.remember_token
#   - payout_requests.payment_details
AUTHORIZED_COLUMNS: dict[str, tuple[str, ...]] = {
    "statuses": (
        "id",
        "name",
        "min_tokens",
        "badge_img_url",
        "benefits_description",
        "color",
        "rank",
        "annual_price",
        "lifetime_price",
        "is_lifetime",
        "priority_level",
        "created_at",
        "updated_at",
    ),
    "users": (
        "id",
        "email",
        "must_change_password",
        "is_active",
        "role",
        "status_id",
        "is_lifetime_member",
        "lifetime_granted_at",
        "kyc_status",
        "preferred_locale",
        "two_factor_enabled",
        "email_verified_at",
        "created_at",
        "updated_at",
    ),
    "profiles": (
        "id",
        "user_id",
        "first_name",
        "last_name",
        "phone",
        "address",
        "city",
        "country",
        "nationality",
        "birth_date",
        "avatar_url",
        "created_at",
        "updated_at",
    ),
    "wallets": (
        "id",
        "user_id",
        "balance",
        "token_balance",
        "currency",
        "is_locked",
        "created_at",
        "updated_at",
    ),
    "kyc_documents": (
        "id",
        "user_id",
        "document_type",
        "identity_type",
        "file_path",
        "status",
        "admin_comment",
        "verified_by",
        "verified_at",
        "created_at",
        "updated_at",
    ),
    "gamification_configs": (
        "id",
        "key",
        "value",
        "description",
        "created_at",
        "updated_at",
    ),
    "token_transactions": (
        "id",
        "user_id",
        "type",
        "amount",
        "description",
        "reference_type",
        "reference_id",
        "balance_after",
        "created_at",
    ),
    "transactions": (
        "id",
        "user_id",
        "wallet_id",
        "type",
        "reference_type",
        "reference_id",
        "amount",
        "currency",
        "balance_before",
        "balance_after",
        "status",
        "payment_method",
        "stripe_payment_id",
        "stripe_payment_intent",
        "receipt_path",
        "description",
        "metadata",
        "completed_at",
        "created_at",
        "updated_at",
    ),
    "projects": (
        "id",
        "proposed_by_user_id",
        "proposal_currency",
        "created_by",
        "title",
        "description",
        "category",
        "country",
        "target_amount",
        "currency",
        "current_amount",
        "min_investment",
        "expected_return",
        "status",
        "start_date",
        "end_date",
        "images",
        "completed_at",
        "completion_notes",
        "translation_metadata",
        "needs_translation",
        "source_locale",
        "created_at",
        "updated_at",
    ),
    "project_documents": (
        "id",
        "project_id",
        "title",
        "type",
        "file_path",
        "is_public",
        "uploaded_by",
        "created_at",
        "updated_at",
    ),
    "investments": (
        "id",
        "user_id",
        "project_id",
        "amount",
        "currency",
        "original_amount",
        "original_currency",
        "exchange_rate",
        "tokens_earned",
        "status",
        "payment_method",
        "stripe_checkout_session_id",
        "stripe_payment_intent_id",
        "stripe_charge_id",
        "invested_at",
        "paid_at",
        "refunded_at",
        "refunded_amount",
        "contract_path",
        "metadata",
        "created_at",
        "updated_at",
    ),
    "events": (
        "id",
        "created_by",
        "title",
        "description",
        "event_date",
        "duration_minutes",
        "token_cost",
        "amount",
        "currency",
        "max_participants",
        "current_participants",
        "meeting_link",
        "img_path",
        "status",
        "translation_metadata",
        "created_at",
        "updated_at",
    ),
    "event_registrations": (
        "id",
        "user_id",
        "event_id",
        "tokens_spent",
        "amount_spent",
        "registered_at",
        "attended",
        "feedback",
        "rating",
        "created_at",
        "updated_at",
    ),
    "notifications": (
        "id",
        "user_id",
        "type",
        "channel",
        "title",
        "message",
        "data",
        "sent_at",
        "read_at",
        "created_at",
    ),
    "audit_logs": (
        "id",
        "user_id",
        "action",
        "entity_type",
        "entity_id",
        "ip_address",
        "user_agent",
        "old_values",
        "new_values",
        "metadata",
        "created_at",
    ),
    "payout_requests": (
        "id",
        "user_id",
        "amount",
        "status",
        "payment_method",
        "processed_by",
        "processed_at",
        "rejection_reason",
        "created_at",
        "updated_at",
    ),
    "user_subscriptions": (
        "id",
        "user_id",
        "status_id",
        "type",
        "starts_at",
        "expires_at",
        "granted_by",
        "is_active",
        "stripe_session_id",
        "created_at",
        "updated_at",
    ),
}

SCHEMA_DDL_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE statuses (
        id BIGSERIAL PRIMARY KEY,
        name JSONB NOT NULL,
        min_tokens INTEGER NOT NULL DEFAULT 0,
        badge_img_url VARCHAR(255),
        benefits_description JSONB,
        color VARCHAR(7) NOT NULL DEFAULT '#CD7F32',
        rank INTEGER NOT NULL DEFAULT 0,
        annual_price NUMERIC(8, 2),
        lifetime_price NUMERIC(8, 2),
        is_lifetime BOOLEAN NOT NULL DEFAULT FALSE,
        priority_level INTEGER NOT NULL DEFAULT 6,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE users (
        id BIGSERIAL PRIMARY KEY,
        email VARCHAR(255) NOT NULL UNIQUE,
        password VARCHAR(255) NOT NULL,
        must_change_password BOOLEAN NOT NULL DEFAULT FALSE,
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        role VARCHAR(50) NOT NULL DEFAULT 'member' CHECK (role IN ('member', 'admin')),
        status_id BIGINT REFERENCES statuses(id) ON DELETE SET NULL,
        is_lifetime_member BOOLEAN NOT NULL DEFAULT FALSE,
        lifetime_granted_at TIMESTAMPTZ,
        kyc_status VARCHAR(50) NOT NULL DEFAULT 'pending'
            CHECK (kyc_status IN ('pending', 'submitted', 'approved', 'rejected')),
        preferred_locale VARCHAR(5) NOT NULL DEFAULT 'fr',
        two_factor_enabled BOOLEAN NOT NULL DEFAULT FALSE,
        email_verified_at TIMESTAMPTZ,
        remember_token VARCHAR(100),
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_users_role ON users(role)",
    "CREATE INDEX idx_users_kyc_status ON users(kyc_status)",
    "CREATE INDEX idx_users_status_id ON users(status_id)",
    """
    CREATE TABLE profiles (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
        first_name VARCHAR(255),
        last_name VARCHAR(255),
        phone VARCHAR(20),
        address VARCHAR(255),
        city VARCHAR(255),
        country VARCHAR(2),
        nationality VARCHAR(2),
        birth_date DATE,
        avatar_url VARCHAR(255),
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE wallets (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL UNIQUE REFERENCES users(id) ON DELETE CASCADE,
        balance NUMERIC(15, 2) NOT NULL DEFAULT 0,
        token_balance NUMERIC(15, 2) NOT NULL DEFAULT 0,
        currency VARCHAR(3) NOT NULL DEFAULT 'CAD',
        is_locked BOOLEAN NOT NULL DEFAULT FALSE,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_wallets_is_locked ON wallets(is_locked)",
    """
    CREATE TABLE kyc_documents (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        document_type VARCHAR(50) NOT NULL,
        identity_type VARCHAR(50),
        file_path VARCHAR(255) NOT NULL,
        status VARCHAR(50) NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'approved', 'rejected')),
        admin_comment TEXT,
        verified_by BIGINT REFERENCES users(id) ON DELETE SET NULL,
        verified_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_kyc_documents_status ON kyc_documents(status)",
    "CREATE INDEX idx_kyc_documents_user_doc_type ON kyc_documents(user_id, document_type)",
    """
    CREATE TABLE gamification_configs (
        id BIGSERIAL PRIMARY KEY,
        key VARCHAR(255) NOT NULL UNIQUE,
        value VARCHAR(255) NOT NULL,
        description JSONB,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    """
    CREATE TABLE token_transactions (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        type VARCHAR(50) NOT NULL CHECK (type IN ('credit', 'debit')),
        amount NUMERIC(15, 2) NOT NULL,
        description VARCHAR(255) NOT NULL,
        reference_type VARCHAR(255),
        reference_id BIGINT,
        balance_after NUMERIC(15, 2) NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX idx_token_transactions_type ON token_transactions(type)",
    "CREATE INDEX idx_token_transactions_ref ON token_transactions(reference_type, reference_id)",
    "CREATE INDEX idx_token_transactions_user_created ON token_transactions(user_id, created_at)",
    """
    CREATE TABLE transactions (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        wallet_id BIGINT REFERENCES wallets(id) ON DELETE SET NULL,
        type VARCHAR(50) NOT NULL CHECK (type IN ('deposit', 'withdrawal')),
        reference_type VARCHAR(255),
        reference_id BIGINT,
        amount NUMERIC(15, 2) NOT NULL,
        currency VARCHAR(3) NOT NULL DEFAULT 'CAD',
        balance_before NUMERIC(15, 2),
        balance_after NUMERIC(15, 2),
        status VARCHAR(50) NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'processing', 'completed', 'failed', 'refunded')),
        payment_method VARCHAR(50),
        stripe_payment_id VARCHAR(255),
        stripe_payment_intent VARCHAR(255),
        receipt_path VARCHAR(255),
        description VARCHAR(255),
        metadata JSONB,
        completed_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_transactions_type ON transactions(type)",
    "CREATE INDEX idx_transactions_status ON transactions(status)",
    "CREATE INDEX idx_transactions_user_status ON transactions(user_id, status)",
    "CREATE INDEX idx_transactions_ref ON transactions(reference_type, reference_id)",
    """
    CREATE TABLE projects (
        id BIGSERIAL PRIMARY KEY,
        proposed_by_user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
        proposal_currency VARCHAR(10),
        created_by BIGINT REFERENCES users(id) ON DELETE SET NULL,
        title JSONB NOT NULL,
        description JSONB NOT NULL,
        category VARCHAR(50) NOT NULL
            CHECK (category IN ('real_estate', 'business', 'startup')),
        country VARCHAR(3),
        target_amount NUMERIC(15, 2) NOT NULL,
        currency VARCHAR(3) NOT NULL DEFAULT 'CAD',
        current_amount NUMERIC(15, 2) NOT NULL DEFAULT 0,
        min_investment NUMERIC(15, 2) NOT NULL DEFAULT 100,
        expected_return NUMERIC(5, 2) NOT NULL DEFAULT 0,
        status VARCHAR(50) NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft', 'open', 'closed', 'funded', 'completed', 'cancelled')),
        start_date DATE,
        end_date DATE,
        images JSONB,
        completed_at DATE,
        completion_notes TEXT,
        translation_metadata JSONB,
        needs_translation BOOLEAN NOT NULL DEFAULT FALSE,
        source_locale VARCHAR(2) NOT NULL DEFAULT 'fr',
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_projects_status ON projects(status)",
    "CREATE INDEX idx_projects_category ON projects(category)",
    "CREATE INDEX idx_projects_currency ON projects(currency)",
    """
    CREATE TABLE project_documents (
        id BIGSERIAL PRIMARY KEY,
        project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        title JSONB NOT NULL,
        type VARCHAR(50) NOT NULL
            CHECK (type IN ('business_plan', 'financial_report', 'legal', 'photos')),
        file_path VARCHAR(255) NOT NULL,
        is_public BOOLEAN NOT NULL DEFAULT FALSE,
        uploaded_by BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_project_documents_type ON project_documents(type)",
    "CREATE INDEX idx_project_documents_is_public ON project_documents(is_public)",
    """
    CREATE TABLE investments (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        project_id BIGINT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
        amount NUMERIC(15, 2) NOT NULL,
        currency VARCHAR(3) NOT NULL DEFAULT 'CAD',
        original_amount NUMERIC(15, 2),
        original_currency VARCHAR(3),
        exchange_rate NUMERIC(12, 6),
        tokens_earned NUMERIC(15, 2) NOT NULL DEFAULT 0,
        status VARCHAR(50) NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'completed', 'cancelled', 'refunded')),
        payment_method VARCHAR(50) NOT NULL DEFAULT 'stripe',
        stripe_checkout_session_id VARCHAR(255),
        stripe_payment_intent_id VARCHAR(255),
        stripe_charge_id VARCHAR(255),
        invested_at TIMESTAMPTZ,
        paid_at TIMESTAMPTZ,
        refunded_at TIMESTAMPTZ,
        refunded_amount NUMERIC(15, 2),
        contract_path VARCHAR(255),
        metadata JSONB,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_investments_status ON investments(status)",
    "CREATE INDEX idx_investments_user_status ON investments(user_id, status)",
    "CREATE INDEX idx_investments_project_status ON investments(project_id, status)",
    "CREATE INDEX idx_investments_stripe_session ON investments(stripe_checkout_session_id)",
    "CREATE INDEX idx_investments_stripe_intent ON investments(stripe_payment_intent_id)",
    "CREATE INDEX idx_investments_payment_method ON investments(payment_method)",
    """
    CREATE TABLE events (
        id BIGSERIAL PRIMARY KEY,
        created_by BIGINT REFERENCES users(id) ON DELETE SET NULL,
        title JSONB NOT NULL,
        description JSONB NOT NULL,
        event_date TIMESTAMPTZ NOT NULL,
        duration_minutes INTEGER NOT NULL DEFAULT 60,
        token_cost NUMERIC(15, 2) NOT NULL DEFAULT 0,
        amount NUMERIC(15, 2),
        currency VARCHAR(3) NOT NULL DEFAULT 'CAD',
        max_participants INTEGER NOT NULL DEFAULT 100,
        current_participants INTEGER NOT NULL DEFAULT 0,
        meeting_link VARCHAR(255),
        img_path VARCHAR(255),
        status VARCHAR(50) NOT NULL DEFAULT 'draft'
            CHECK (status IN ('draft', 'upcoming', 'live', 'completed', 'cancelled')),
        translation_metadata JSONB,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_events_status ON events(status)",
    "CREATE INDEX idx_events_event_date ON events(event_date)",
    """
    CREATE TABLE event_registrations (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        event_id BIGINT NOT NULL REFERENCES events(id) ON DELETE CASCADE,
        tokens_spent NUMERIC(15, 2) NOT NULL DEFAULT 0,
        amount_spent NUMERIC(15, 2),
        registered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        attended BOOLEAN NOT NULL DEFAULT FALSE,
        feedback TEXT,
        rating SMALLINT CHECK (rating IS NULL OR (rating >= 1 AND rating <= 5)),
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ,
        UNIQUE (user_id, event_id)
    )
    """,
    "CREATE INDEX idx_event_registrations_attended ON event_registrations(attended)",
    """
    CREATE TABLE notifications (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        type VARCHAR(50) NOT NULL CHECK (type IN ('email', 'push', 'in_app')),
        channel VARCHAR(50) NOT NULL
            CHECK (channel IN ('investment', 'kyc', 'event', 'wallet', 'system')),
        title JSONB NOT NULL,
        message JSONB NOT NULL,
        data JSONB,
        sent_at TIMESTAMPTZ,
        read_at TIMESTAMPTZ,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX idx_notifications_type ON notifications(type)",
    "CREATE INDEX idx_notifications_channel ON notifications(channel)",
    "CREATE INDEX idx_notifications_read_at ON notifications(read_at)",
    "CREATE INDEX idx_notifications_user_read_at ON notifications(user_id, read_at)",
    """
    CREATE TABLE two_factor_auths (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        code VARCHAR(6) NOT NULL,
        expires_at TIMESTAMPTZ NOT NULL,
        verified BOOLEAN NOT NULL DEFAULT FALSE,
        attempts SMALLINT NOT NULL DEFAULT 0,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX idx_two_factor_auths_user_code ON two_factor_auths(user_id, code)",
    "CREATE INDEX idx_two_factor_auths_expires_at ON two_factor_auths(expires_at)",
    """
    CREATE TABLE audit_logs (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT REFERENCES users(id) ON DELETE SET NULL,
        action VARCHAR(255) NOT NULL,
        entity_type VARCHAR(255) NOT NULL,
        entity_id BIGINT NOT NULL,
        ip_address VARCHAR(45),
        user_agent VARCHAR(255),
        old_values JSONB,
        new_values JSONB,
        metadata JSONB,
        created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
    )
    """,
    "CREATE INDEX idx_audit_logs_action ON audit_logs(action)",
    "CREATE INDEX idx_audit_logs_entity ON audit_logs(entity_type, entity_id)",
    "CREATE INDEX idx_audit_logs_user_created ON audit_logs(user_id, created_at)",
    """
    CREATE TABLE payout_requests (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        amount NUMERIC(15, 2) NOT NULL,
        status VARCHAR(50) NOT NULL DEFAULT 'pending'
            CHECK (status IN ('pending', 'approved', 'paid', 'rejected')),
        payment_method VARCHAR(50) NOT NULL,
        payment_details JSONB,
        processed_by BIGINT REFERENCES users(id) ON DELETE SET NULL,
        processed_at TIMESTAMPTZ,
        rejection_reason TEXT,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ
    )
    """,
    "CREATE INDEX idx_payout_requests_status ON payout_requests(status)",
    "CREATE INDEX idx_payout_requests_user_status ON payout_requests(user_id, status)",
    """
    CREATE TABLE user_subscriptions (
        id BIGSERIAL PRIMARY KEY,
        user_id BIGINT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        status_id BIGINT NOT NULL REFERENCES statuses(id),
        type VARCHAR(20) NOT NULL DEFAULT 'annual'
            CHECK (type IN ('annual', 'lifetime')),
        starts_at TIMESTAMPTZ NOT NULL,
        expires_at TIMESTAMPTZ,
        granted_by BIGINT NOT NULL REFERENCES users(id),
        is_active BOOLEAN NOT NULL DEFAULT TRUE,
        stripe_session_id VARCHAR(255) UNIQUE,
        created_at TIMESTAMPTZ,
        updated_at TIMESTAMPTZ,
        CHECK (
            (type = 'lifetime' AND expires_at IS NULL)
            OR (type = 'annual' AND expires_at IS NOT NULL)
        )
    )
    """,
    "CREATE INDEX idx_user_subscriptions_user_active ON user_subscriptions(user_id, is_active)",
)


def apply_schema(
    conn: psycopg.Connection[Any],
    *,
    readonly_user: str,
    readonly_password: str,
    statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS,
) -> None:
    """Recreate all 18 domain tables and configure the strictly read-only role."""
    if statement_timeout_ms <= 0:
        raise ValueError("statement_timeout_ms must be positive")

    role_ident = sql.Identifier(readonly_user)
    with conn.cursor() as cur:
        cur.execute("SELECT current_database()")
        db_row = cur.fetchone()
        assert db_row is not None
        db_ident = sql.Identifier(str(db_row[0]))

        # Ensure read-only role exists with strict session defaults
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (readonly_user,))
        if cur.fetchone() is None:
            cur.execute(
                sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                    role_ident, sql.Literal(readonly_password)
                )
            )
        else:
            cur.execute(
                sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {}").format(
                    role_ident, sql.Literal(readonly_password)
                )
            )

        cur.execute(
            sql.SQL(
                "ALTER ROLE {} NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT"
            ).format(role_ident)
        )
        cur.execute(
            sql.SQL(
                "ALTER ROLE {} SET default_transaction_read_only = on"
            ).format(role_ident)
        )
        cur.execute(
            sql.SQL("ALTER ROLE {} SET statement_timeout = {}").format(
                role_ident, sql.Literal(f"{statement_timeout_ms}ms")
            )
        )

        # Drop tables in reverse dependency order
        for table in reversed(ALL_TABLES):
            cur.execute(
                sql.SQL("DROP TABLE IF EXISTS public.{} CASCADE").format(
                    sql.Identifier(table)
                )
            )

        # Recreate schema objects
        for ddl in SCHEMA_DDL_STATEMENTS:
            cur.execute(ddl)

        # Lock down database TEMP privilege, schema creation, and table privileges
        cur.execute(
            sql.SQL("REVOKE TEMP ON DATABASE {} FROM PUBLIC").format(db_ident)
        )
        cur.execute(
            sql.SQL("REVOKE TEMP ON DATABASE {} FROM {}").format(db_ident, role_ident)
        )
        cur.execute("REVOKE CREATE ON SCHEMA public FROM PUBLIC")
        cur.execute(
            sql.SQL("REVOKE ALL ON SCHEMA public FROM {}").format(role_ident)
        )
        cur.execute(
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role_ident)
        )
        cur.execute(
            sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(
                role_ident
            )
        )
        cur.execute(
            sql.SQL("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {}").format(
                role_ident
            )
        )

        for table in ALL_TABLES:
            cur.execute(
                sql.SQL("REVOKE ALL ON TABLE public.{} FROM PUBLIC").format(
                    sql.Identifier(table)
                )
            )
            authorized_cols = AUTHORIZED_COLUMNS.get(table, ())
            if authorized_cols:
                cols = sql.SQL(", ").join(
                    sql.Identifier(col) for col in authorized_cols
                )
                cur.execute(
                    sql.SQL("GRANT SELECT ({}) ON TABLE public.{} TO {}").format(
                        cols, sql.Identifier(table), role_ident
                    )
                )
