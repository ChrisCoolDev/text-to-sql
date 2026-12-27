"""Independent test-side expectations for the 18-table domain schema (non-tautological)."""

from __future__ import annotations

ALL_18_TABLES: frozenset[str] = frozenset(
    {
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
    }
)

RESTRICTED_COLUMN_TABLES: frozenset[str] = frozenset({"users", "payout_requests"})

AUTHORIZED_17_TABLES: frozenset[str] = ALL_18_TABLES - {"two_factor_auths"}

UNRESTRICTED_15_TABLES: frozenset[str] = AUTHORIZED_17_TABLES - RESTRICTED_COLUMN_TABLES

EXPECTED_AUTHORIZED_COLUMNS: dict[str, frozenset[str]] = {
    "statuses": frozenset(
        {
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
        }
    ),
    "users": frozenset(
        {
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
        }
    ),
    "profiles": frozenset(
        {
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
        }
    ),
    "wallets": frozenset(
        {
            "id",
            "user_id",
            "balance",
            "token_balance",
            "currency",
            "is_locked",
            "created_at",
            "updated_at",
        }
    ),
    "kyc_documents": frozenset(
        {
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
        }
    ),
    "gamification_configs": frozenset(
        {"id", "key", "value", "description", "created_at", "updated_at"}
    ),
    "token_transactions": frozenset(
        {
            "id",
            "user_id",
            "type",
            "amount",
            "description",
            "reference_type",
            "reference_id",
            "balance_after",
            "created_at",
        }
    ),
    "transactions": frozenset(
        {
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
        }
    ),
    "projects": frozenset(
        {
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
        }
    ),
    "project_documents": frozenset(
        {
            "id",
            "project_id",
            "title",
            "type",
            "file_path",
            "is_public",
            "uploaded_by",
            "created_at",
            "updated_at",
        }
    ),
    "investments": frozenset(
        {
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
        }
    ),
    "events": frozenset(
        {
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
        }
    ),
    "event_registrations": frozenset(
        {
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
        }
    ),
    "notifications": frozenset(
        {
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
        }
    ),
    "audit_logs": frozenset(
        {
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
        }
    ),
    "payout_requests": frozenset(
        {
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
        }
    ),
    "user_subscriptions": frozenset(
        {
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
        }
    ),
}
