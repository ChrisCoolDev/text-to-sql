"""PostgreSQL DDL and column-level read-only permissions for the 5 core tables."""

from __future__ import annotations

from typing import Any

import psycopg
from psycopg import sql

from text_to_sql.config import DEFAULT_STATEMENT_TIMEOUT_MS

CORE_TABLES: tuple[str, ...] = (
    "statuses",
    "users",
    "profiles",
    "projects",
    "investments",
)

# Single source of truth for columns readable by the read-only role.
# users.password and users.remember_token are intentionally excluded (ADR 0002).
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
}

CORE_DDL_STATEMENTS: tuple[str, ...] = (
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
)


def apply_core_schema(
    conn: psycopg.Connection[Any],
    *,
    readonly_user: str,
    readonly_password: str,
    statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS,
) -> None:
    """Recreate the 5 core tables and configure the strictly read-only role."""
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
        for table in reversed(CORE_TABLES):
            cur.execute(
                sql.SQL("DROP TABLE IF EXISTS public.{} CASCADE").format(
                    sql.Identifier(table)
                )
            )

        # Recreate schema objects
        for ddl in CORE_DDL_STATEMENTS:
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

        for table in CORE_TABLES:
            cols = sql.SQL(", ").join(
                sql.Identifier(col) for col in AUTHORIZED_COLUMNS[table]
            )
            cur.execute(
                sql.SQL("REVOKE ALL ON TABLE public.{} FROM PUBLIC").format(
                    sql.Identifier(table)
                )
            )
            cur.execute(
                sql.SQL("GRANT SELECT ({}) ON TABLE public.{} TO {}").format(
                    cols, sql.Identifier(table), role_ident
                )
            )
