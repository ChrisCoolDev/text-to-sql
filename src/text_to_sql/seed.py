"""Deterministic seeder for the full 18-table crowd-investing schema using COPY FROM STDIN."""

from __future__ import annotations

import json
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, get_args

import psycopg
from psycopg import sql

from text_to_sql.config import DatabaseConfig
from text_to_sql.schema import ALL_TABLES, apply_schema

SEED_VALUE = 20260411
BASE_TIME = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)

SeedProfile = Literal["small", "large"]
SEED_PROFILES: tuple[SeedProfile, ...] = get_args(SeedProfile)


@dataclass(frozen=True)
class SeedReport:
    profile: SeedProfile
    table_counts: dict[str, int]
    table_fingerprints: dict[str, str]
    total_rows: int


@dataclass(frozen=True)
class _ProfileSpec:
    name: SeedProfile
    user_count: int
    admin_count: int
    inactive_member_count: int
    project_count: int
    projects_without_fr: int
    desynced_project_count: int
    docs_per_project: int
    investment_count: int
    investing_member_count: int
    event_count: int
    events_without_fr: int
    event_registration_count: int
    fiat_transaction_count: int
    payout_request_count: int
    kyc_member_count: int
    history_subscription_limit: int
    notification_count: int
    two_factor_count: int
    audit_log_count: int


_PROFILE_SPECS: dict[SeedProfile, _ProfileSpec] = {
    "small": _ProfileSpec(
        name="small",
        user_count=60,
        admin_count=5,
        inactive_member_count=8,
        project_count=24,
        projects_without_fr=3,
        desynced_project_count=4,
        docs_per_project=1,
        investment_count=120,
        investing_member_count=45,
        event_count=12,
        events_without_fr=1,
        event_registration_count=36,
        fiat_transaction_count=60,
        payout_request_count=20,
        kyc_member_count=25,
        history_subscription_limit=10,
        notification_count=40,
        two_factor_count=15,
        audit_log_count=30,
    ),
    "large": _ProfileSpec(
        name="large",
        user_count=20_000,
        admin_count=20,
        inactive_member_count=2_000,
        project_count=400,
        projects_without_fr=20,
        desynced_project_count=20,
        docs_per_project=3,
        investment_count=80_000,
        investing_member_count=16_000,
        event_count=120,
        events_without_fr=8,
        event_registration_count=18_000,
        fiat_transaction_count=60_000,
        payout_request_count=8_000,
        kyc_member_count=15_000,
        history_subscription_limit=5_000,
        notification_count=45_000,
        two_factor_count=6_000,
        audit_log_count=35_000,
    ),
}


@dataclass(frozen=True)
class _SeedContext:
    admin_ids: tuple[int, ...]
    member_ids: tuple[int, ...]
    user_currencies: dict[int, str]
    user_kyc_status: dict[int, str]
    user_status_id: dict[int, int]
    user_created_at: dict[int, datetime]
    two_factor_user_ids: tuple[int, ...]


@dataclass(frozen=True)
class _TokenMovement:
    user_id: int
    tokens: Decimal
    occurred_at: datetime
    source_id: int


@dataclass(frozen=True)
class _TokenLedgerEntry:
    occurred_at: datetime
    user_id: int
    tx_type: Literal["credit", "debit"]
    amount: Decimal
    description: str
    reference_type: str | None
    reference_id: int | None


@dataclass(frozen=True)
class _RegistrableEvent:
    event_id: int
    status: str
    token_cost: Decimal
    amount: Decimal | None
    event_date: datetime
    created_at: datetime


@dataclass(frozen=True)
class _EventTemplate:
    status: str
    currency: str
    token_cost: Decimal
    amount: Decimal | None
    day_offset: int


_STATUS_FIXTURES: tuple[dict[str, Any], ...] = (
    {
        "id": 1,
        "name": {"fr": "Bronze", "en": "Bronze", "es": "Bronce"},
        "min_tokens": 0,
        "badge_img_url": "/badges/bronze.png",
        "benefits_description": {
            "fr": "Accès standard aux projets ouverts",
            "en": "Standard access to open projects",
            "es": "Acceso estándar a proyectos abiertos",
        },
        "color": "#CD7F32",
        "rank": 1,
        "annual_price": None,
        "lifetime_price": None,
        "is_lifetime": False,
        "priority_level": 6,
    },
    {
        "id": 2,
        "name": {"fr": "Argent", "en": "Silver", "es": "Plata"},
        "min_tokens": 500,
        "badge_img_url": "/badges/silver.png",
        "benefits_description": {
            "fr": "Accès prioritaire 24h et événements trimestriels",
            "en": "24h early access and quarterly events",
            "es": "Acceso anticipado 24h y eventos trimestrales",
        },
        "color": "#C0C0C0",
        "rank": 2,
        "annual_price": Decimal("10.00"),
        "lifetime_price": None,
        "is_lifetime": False,
        "priority_level": 5,
    },
    {
        "id": 3,
        "name": {"fr": "Or", "en": "Gold", "es": "Oro"},
        "min_tokens": 2000,
        "badge_img_url": "/badges/gold.png",
        "benefits_description": {
            "fr": "Accès prioritaire 48h et frais réduits",
            "en": "48h early access and reduced fees",
            "es": "Acceso anticipado 48h y tarifas reducidas",
        },
        "color": "#FFD700",
        "rank": 3,
        "annual_price": Decimal("15.00"),
        "lifetime_price": None,
        "is_lifetime": False,
        "priority_level": 4,
    },
    {
        "id": 4,
        "name": {"fr": "Platine", "en": "Platinum", "es": "Platino"},
        "min_tokens": 5000,
        "badge_img_url": "/badges/platinum.png",
        "benefits_description": {
            "fr": "Accès VIP, webinaires privés et analyses dédiées",
            "en": "VIP access, private webinars and dedicated briefs",
            "es": "Acceso VIP, seminarios privados y análisis dedicados",
        },
        "color": "#E5E4E2",
        "rank": 4,
        "annual_price": Decimal("25.00"),
        "lifetime_price": None,
        "is_lifetime": False,
        "priority_level": 3,
    },
    {
        "id": 5,
        "name": {"fr": "Lifetime Or", "en": "Lifetime Gold", "es": "Lifetime Oro"},
        "min_tokens": 0,
        "badge_img_url": "/badges/gold-lifetime.png",
        "benefits_description": {
            "fr": "Avantages Or à vie sans renouvellement annuel",
            "en": "Lifetime Gold benefits with no annual renewal",
            "es": "Beneficios Oro de por vida sin renovación anual",
        },
        "color": "#F4A520",
        "rank": 5,
        "annual_price": None,
        "lifetime_price": Decimal("100.00"),
        "is_lifetime": True,
        "priority_level": 2,
    },
    {
        "id": 6,
        "name": {
            "fr": "Lifetime Platine",
            "en": "Lifetime Platinum",
            "es": "Lifetime Platino",
        },
        "min_tokens": 0,
        "badge_img_url": "/badges/platinum-lifetime.png",
        "benefits_description": {
            "fr": "Avantages Platine à vie et invitations exclusives",
            "en": "Lifetime Platinum benefits and exclusive invitations",
            "es": "Beneficios Platino de por vida e invitaciones exclusivas",
        },
        "color": "#7B2FBE",
        "rank": 6,
        "annual_price": None,
        "lifetime_price": Decimal("250.00"),
        "is_lifetime": True,
        "priority_level": 1,
    },
)

_GAMIFICATION_CONFIGS: tuple[dict[str, Any], ...] = (
    {
        "key": "token_ratio",
        "value": "0.10",
        "description": {
            "fr": "Nombre de tokens crédités par unité monétaire investie",
            "en": "Tokens credited per monetary unit invested",
            "es": "Tokens acreditados por unidad monetaria invertida",
        },
    },
    {
        "key": "min_investment",
        "value": "100",
        "description": {
            "fr": "Montant minimal d'un investissement standard",
            "en": "Minimum standard investment amount",
            "es": "Monto mínimo de una inversión estándar",
        },
    },
    {
        "key": "kyc_bonus_tokens",
        "value": "50",
        "description": {
            "fr": "Bonus de tokens à l'approbation KYC",
            "en": "Bonus tokens granted upon KYC approval",
            "es": "Bono de tokens tras la aprobación KYC",
        },
    },
    {
        "key": "event_attendance_tokens",
        "value": "25",
        "description": {
            "fr": "Tokens crédités pour présence confirmée à un événement",
            "en": "Tokens awarded for confirmed event attendance",
            "es": "Tokens otorgados por asistencia confirmada a un evento",
        },
    },
    {
        "key": "referral_bonus_tokens",
        "value": "150",
        "description": {
            "fr": "Bonus de parrainage d'un nouveau membre investisseur",
            "en": "Referral bonus when an invited member invests",
            "es": "Bono de recomendación cuando un miembro invitado invierte",
        },
    },
)

_FIRST_NAMES = (
    "Amina",
    "Camille",
    "David",
    "Elena",
    "Fatou",
    "Gabriel",
    "Hana",
    "Ibrahim",
    "Julie",
    "Karim",
    "Lucas",
    "Mariam",
    "Nadia",
    "Olivier",
    "Sami",
    "Yasmine",
)
_LAST_NAMES = (
    "Bouchard",
    "Diallo",
    "Dubois",
    "Gagnon",
    "Kone",
    "Laurent",
    "Martin",
    "Moreau",
    "Ndiaye",
    "Ouedraogo",
    "Roy",
    "Tremblay",
)
# (country_code, city, preferred_locale, wallet_currency)
_COUNTRIES_CITIES: tuple[tuple[str, str, str, str], ...] = (
    ("CA", "Montreal", "fr", "CAD"),
    ("CA", "Toronto", "en", "CAD"),
    ("FR", "Paris", "fr", "EUR"),
    ("FR", "Lyon", "fr", "EUR"),
    ("US", "New York", "en", "USD"),
    ("SN", "Dakar", "fr", "EUR"),
    ("CI", "Abidjan", "fr", "USD"),
    ("ES", "Madrid", "es", "EUR"),
)

_EVENT_TEMPLATES: tuple[_EventTemplate, ...] = (
    _EventTemplate("completed", "CAD", Decimal("50.00"), None, -90),
    _EventTemplate("completed", "EUR", Decimal("0.00"), Decimal("35.00"), -70),
    _EventTemplate("completed", "USD", Decimal("40.00"), Decimal("20.00"), -50),
    _EventTemplate("completed", "CAD", Decimal("0.00"), None, -35),
    _EventTemplate("live", "EUR", Decimal("30.00"), None, 0),
    _EventTemplate("upcoming", "USD", Decimal("0.00"), Decimal("45.00"), 10),
    _EventTemplate("upcoming", "CAD", Decimal("60.00"), Decimal("25.00"), 20),
    _EventTemplate("upcoming", "EUR", Decimal("20.00"), None, 30),
    _EventTemplate("upcoming", "USD", Decimal("0.00"), None, 40),
    _EventTemplate("cancelled", "CAD", Decimal("50.00"), Decimal("30.00"), -15),
    _EventTemplate("draft", "EUR", Decimal("0.00"), Decimal("50.00"), 60),
    _EventTemplate("upcoming", "USD", Decimal("25.00"), None, 25),
)


def _json_str(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _copy_rows(
    cur: psycopg.Cursor[Any],
    table: str,
    columns: tuple[str, ...],
    rows: Iterable[tuple[Any, ...]],
) -> None:
    copy_sql = sql.SQL("COPY public.{} ({}) FROM STDIN").format(
        sql.Identifier(table),
        sql.SQL(", ").join(sql.Identifier(col) for col in columns),
    )
    with cur.copy(copy_sql) as copy:
        for row in rows:
            copy.write_row(row)


def _spread_days_before(index: int, total: int, *, min_days: int, max_days: int) -> int:
    """Deterministically map 1-based index across [min_days, max_days] days before BASE_TIME."""
    if total <= 1:
        return max_days
    span = max_days - min_days
    return max_days - ((index - 1) * span) // (total - 1)


def _compute_table_stats(
    conn: psycopg.Connection[Any],
) -> tuple[dict[str, int], dict[str, str]]:
    counts: dict[str, int] = {}
    fingerprints: dict[str, str] = {}
    with conn.cursor() as cur:
        cur.execute("SET LOCAL TIME ZONE 'UTC'")
        for table in ALL_TABLES:
            cur.execute(
                sql.SQL(
                    """
                    SELECT
                        COUNT(*),
                        encode(
                            sha256(
                                convert_to(
                                    COALESCE(
                                        string_agg(
                                            encode(sha256(convert_to(t::text, 'UTF8')), 'hex'),
                                            E'\\n'
                                            ORDER BY t.id
                                        ),
                                        ''
                                    ),
                                    'UTF8'
                                )
                            ),
                            'hex'
                        )
                    FROM public.{} AS t
                    """
                ).format(sql.Identifier(table))
            )
            row = cur.fetchone()
            assert row is not None
            counts[table] = int(row[0])
            fingerprints[table] = str(row[1])
    conn.rollback()
    return counts, fingerprints


def _seed_statuses(cur: psycopg.Cursor[Any]) -> None:
    created_at = BASE_TIME - timedelta(days=400)
    rows = (
        (
            st["id"],
            _json_str(st["name"]),
            st["min_tokens"],
            st["badge_img_url"],
            _json_str(st["benefits_description"]),
            st["color"],
            st["rank"],
            st["annual_price"],
            st["lifetime_price"],
            st["is_lifetime"],
            st["priority_level"],
            created_at,
            created_at,
        )
        for st in _STATUS_FIXTURES
    )
    _copy_rows(
        cur,
        "statuses",
        (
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
        rows,
    )


def _seed_gamification_configs(cur: psycopg.Cursor[Any]) -> None:
    created_at = BASE_TIME - timedelta(days=400)
    rows = (
        (
            cfg_id,
            cfg["key"],
            cfg["value"],
            _json_str(cfg["description"]),
            created_at,
            created_at,
        )
        for cfg_id, cfg in enumerate(_GAMIFICATION_CONFIGS, start=1)
    )
    _copy_rows(
        cur,
        "gamification_configs",
        ("id", "key", "value", "description", "created_at", "updated_at"),
        rows,
    )


def _seed_users_and_profiles(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
    spec: _ProfileSpec,
) -> _SeedContext:
    admin_ids: list[int] = []
    member_ids: list[int] = []
    user_currencies: dict[int, str] = {}
    user_kyc_status: dict[int, str] = {}
    user_status_id: dict[int, int] = {}
    user_created_at: dict[int, datetime] = {}
    two_factor_user_ids: list[int] = []

    kyc_pool = (
        "approved",
        "approved",
        "approved",
        "submitted",
        "pending",
        "rejected",
    )
    inactive_cutoff = spec.admin_count + spec.inactive_member_count
    status_choices = [1, 2, 3, 4, 5, 6]
    status_weights = [30, 22, 18, 12, 10, 8]

    def _user_rows() -> Iterable[tuple[Any, ...]]:
        for user_id in range(1, spec.user_count + 1):
            is_admin = user_id <= spec.admin_count
            role = "admin" if is_admin else "member"
            if is_admin:
                admin_ids.append(user_id)
                status_id = 6
                is_active = True
                kyc_status = "approved"
                is_lifetime = True
            else:
                member_ids.append(user_id)
                status_id = rng.choices(status_choices, weights=status_weights, k=1)[0]
                is_active = user_id > inactive_cutoff
                kyc_status = kyc_pool[(user_id - spec.admin_count - 1) % len(kyc_pool)]
                is_lifetime = status_id in (5, 6)

            _, _, locale, wallet_currency = _COUNTRIES_CITIES[
                (user_id - 1) % len(_COUNTRIES_CITIES)
            ]
            user_currencies[user_id] = wallet_currency
            user_kyc_status[user_id] = kyc_status
            user_status_id[user_id] = status_id

            days_ago = _spread_days_before(
                user_id, spec.user_count, min_days=15, max_days=360
            )
            created_at = BASE_TIME - timedelta(
                days=days_ago, minutes=(user_id * 17) % 1440
            )
            user_created_at[user_id] = created_at
            lifetime_granted_at = (
                created_at + timedelta(days=10) if is_lifetime else None
            )
            email_verified_at = created_at + timedelta(hours=2) if is_active else None
            two_factor_enabled = user_id % 3 == 0
            if two_factor_enabled:
                two_factor_user_ids.append(user_id)

            email = (
                f"admin{user_id}@connector360.test"
                if is_admin
                else f"member{user_id:05d}@connector360.test"
            )
            password_hash = f"$2y$12$seededsecretpasswordhash{user_id:06d}abcdef"
            remember_token = f"tok_{user_id:06d}_{rng.randrange(10**8):08d}"

            yield (
                user_id,
                email,
                password_hash,
                False,
                is_active,
                role,
                status_id,
                is_lifetime,
                lifetime_granted_at,
                kyc_status,
                locale,
                two_factor_enabled,
                email_verified_at,
                remember_token,
                created_at,
                created_at,
            )

    _copy_rows(
        cur,
        "users",
        (
            "id",
            "email",
            "password",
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
            "remember_token",
            "created_at",
            "updated_at",
        ),
        _user_rows(),
    )

    def _profile_rows() -> Iterable[tuple[Any, ...]]:
        for user_id in range(1, spec.user_count + 1):
            country, city, _, _ = _COUNTRIES_CITIES[
                (user_id - 1) % len(_COUNTRIES_CITIES)
            ]
            first_name = _FIRST_NAMES[(user_id - 1) % len(_FIRST_NAMES)]
            last_name = _LAST_NAMES[(user_id * 3) % len(_LAST_NAMES)]
            birth_date = date(
                1975 + (user_id % 25), (user_id % 12) + 1, (user_id % 27) + 1
            )
            created_at = user_created_at[user_id]
            yield (
                user_id,
                user_id,
                first_name,
                last_name,
                f"+1514555{user_id:05d}",
                f"{100 + user_id} Rue Principale",
                city,
                country,
                country,
                birth_date,
                f"/avatars/user-{user_id}.png",
                created_at,
                created_at,
            )

    _copy_rows(
        cur,
        "profiles",
        (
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
        _profile_rows(),
    )

    return _SeedContext(
        admin_ids=tuple(admin_ids),
        member_ids=tuple(member_ids),
        user_currencies=user_currencies,
        user_kyc_status=user_kyc_status,
        user_status_id=user_status_id,
        user_created_at=user_created_at,
        two_factor_user_ids=tuple(two_factor_user_ids),
    )


def _seed_wallets(
    cur: psycopg.Cursor[Any],
    spec: _ProfileSpec,
    ctx: _SeedContext,
    token_balances: dict[int, Decimal],
) -> None:
    def _wallet_rows() -> Iterable[tuple[Any, ...]]:
        for user_id in range(1, spec.user_count + 1):
            fiat_balance = (
                Decimal("0.00")
                if user_id % 10 == 0
                else Decimal(str(250 + (user_id * 175) % 4500)).quantize(Decimal("0.01"))
            )
            is_locked = user_id in (11, 22, 33) or (
                user_id > 60 and user_id % 50 == 0
            )
            created_at = ctx.user_created_at[user_id]
            yield (
                user_id,
                user_id,
                fiat_balance,
                token_balances.get(user_id, Decimal("0.00")),
                ctx.user_currencies[user_id],
                is_locked,
                created_at,
                created_at,
            )

    _copy_rows(
        cur,
        "wallets",
        (
            "id",
            "user_id",
            "balance",
            "token_balance",
            "currency",
            "is_locked",
            "created_at",
            "updated_at",
        ),
        _wallet_rows(),
    )


def _seed_projects_documents_and_investments(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> list[_TokenMovement]:
    """Seed projects, project_documents, and investments; return token-credit movements."""
    categories = ("real_estate", "business", "startup")
    project_statuses = (
        "open",
        "open",
        "funded",
        "completed",
        "closed",
        "draft",
        "cancelled",
    )
    currencies = ("CAD", "USD", "EUR")
    project_countries = {"CAD": "CAN", "USD": "USA", "EUR": "FRA"}
    doc_types = ("business_plan", "financial_report", "legal", "photos")

    project_currencies: dict[int, str] = {}
    project_created_by: dict[int, int] = {}
    project_created_at: dict[int, datetime] = {}
    investable_project_ids: list[int] = []
    non_draft_project_ids: list[int] = []
    no_fr_cutoff = spec.project_count - spec.projects_without_fr
    proposer_pool_size = min(len(ctx.member_ids), max(15, spec.project_count))

    def _project_rows() -> Iterable[tuple[Any, ...]]:
        for project_id in range(1, spec.project_count + 1):
            category = categories[(project_id - 1) % len(categories)]
            status = project_statuses[(project_id - 1) % len(project_statuses)]
            currency = currencies[(project_id - 1) % len(currencies)]
            project_currencies[project_id] = currency
            if status not in ("draft", "cancelled"):
                investable_project_ids.append(project_id)
            if status != "draft":
                non_draft_project_ids.append(project_id)

            target_amount = Decimal(
                str(50000 + (((project_id - 1) % 30) + 1) * 15000)
            ).quantize(Decimal("0.01"))
            min_investment = (
                Decimal("250.00") if project_id % 2 == 0 else Decimal("100.00")
            )
            expected_return = Decimal(f"{6.5 + (project_id % 7) * 1.25:.2f}")
            created_by = ctx.admin_ids[(project_id - 1) % len(ctx.admin_ids)]
            project_created_by[project_id] = created_by
            proposed_by = (
                ctx.member_ids[(project_id - 1) % proposer_pool_size]
                if project_id % 3 == 0
                else None
            )
            days_ago = _spread_days_before(
                project_id, spec.project_count, min_days=15, max_days=300
            )
            created_at = BASE_TIME - timedelta(days=days_ago)
            project_created_at[project_id] = created_at
            start_dt = (created_at + timedelta(days=5)).date()
            end_dt = start_dt + timedelta(days=120)
            completed_at = end_dt if status == "completed" else None

            if project_id > no_fr_cutoff:
                title: dict[str, str] = {
                    "en": f"Global Venture #{project_id} ({category})",
                    "es": f"Proyecto Global #{project_id} ({category})",
                }
                description: dict[str, str] = {
                    "en": f"English-only fallback description for project {project_id}.",
                    "es": f"Descripción en español para el proyecto {project_id}.",
                }
                needs_translation = True
                source_locale = "en"
            else:
                title = {
                    "fr": f"Projet {category.replace('_', ' ').title()} #{project_id}",
                    "en": f"{category.replace('_', ' ').title()} Project #{project_id}",
                    "es": f"Proyecto {category.replace('_', ' ').title()} #{project_id}",
                }
                description = {
                    "fr": f"Opportunité de financement participatif #{project_id} ({currency}).",
                    "en": f"Crowdfunding opportunity #{project_id} ({currency}).",
                    "es": f"Oportunidad de inversión colectiva #{project_id} ({currency}).",
                }
                needs_translation = False
                source_locale = "fr"

            yield (
                project_id,
                proposed_by,
                currency if proposed_by is not None else None,
                created_by,
                _json_str(title),
                _json_str(description),
                category,
                project_countries[currency],
                target_amount,
                currency,
                Decimal("0.00"),
                min_investment,
                expected_return,
                status,
                start_dt,
                end_dt,
                _json_str([f"/projects/{project_id}/cover.jpg"]),
                completed_at,
                "Clôture validée" if completed_at else None,
                _json_str({"reviewed": [source_locale]}),
                needs_translation,
                source_locale,
                created_at,
                created_at,
            )

    _copy_rows(
        cur,
        "projects",
        (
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
        _project_rows(),
    )

    def _project_doc_rows() -> Iterable[tuple[Any, ...]]:
        doc_id = 0
        for project_id in range(1, spec.project_count + 1):
            created_by = project_created_by[project_id]
            base_created = project_created_at[project_id]
            for offset in range(spec.docs_per_project):
                doc_id += 1
                doc_type = doc_types[(project_id - 1 + offset) % len(doc_types)]
                doc_title = {
                    "fr": f"Dossier {doc_type} - Projet #{project_id}",
                    "en": f"{doc_type.replace('_', ' ').title()} - Project #{project_id}",
                    "es": f"Documento {doc_type} - Proyecto #{project_id}",
                }
                doc_ts = base_created + timedelta(days=1 + offset)
                yield (
                    doc_id,
                    project_id,
                    _json_str(doc_title),
                    doc_type,
                    f"/projects/{project_id}/{doc_type}-{offset + 1}.pdf",
                    (project_id + offset) % 2 == 0,
                    created_by,
                    doc_ts,
                    doc_ts,
                )

    _copy_rows(
        cur,
        "project_documents",
        (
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
        _project_doc_rows(),
    )

    investing_members = ctx.member_ids[: spec.investing_member_count]
    num_investing_members = len(investing_members)
    num_investable = len(investable_project_ids)
    num_non_draft = len(non_draft_project_ids)

    completed_n = (spec.investment_count * 70) // 100
    pending_n = (spec.investment_count * 10) // 100
    cancelled_n = (spec.investment_count * 10) // 100
    refunded_n = spec.investment_count - completed_n - pending_n - cancelled_n
    inv_statuses = (
        ["completed"] * completed_n
        + ["pending"] * pending_n
        + ["cancelled"] * cancelled_n
        + ["refunded"] * refunded_n
    )
    rng.shuffle(inv_statuses)

    completed_totals: dict[int, Decimal] = {
        pid: Decimal("0.00") for pid in range(1, spec.project_count + 1)
    }
    amount_token_choices = tuple(
        (amt, (amt / Decimal("10")).quantize(Decimal("0.01")))
        for amt in (
            Decimal("250.00"),
            Decimal("500.00"),
            Decimal("1000.00"),
            Decimal("2500.00"),
            Decimal("5000.00"),
        )
    )
    num_amount_choices = len(amount_token_choices)
    metadata_json = _json_str({"source": f"seed_{spec.name}"})
    zero_dec = Decimal("0.00")
    rate_one = Decimal("1.000000")
    investment_token_credits: list[_TokenMovement] = []

    def _investment_rows() -> Iterable[tuple[Any, ...]]:
        for inv_id, inv_status in enumerate(inv_statuses, start=1):
            user_id = investing_members[rng.randrange(num_investing_members)]
            if inv_status in ("completed", "pending"):
                project_id = investable_project_ids[rng.randrange(num_investable)]
            else:
                project_id = non_draft_project_ids[rng.randrange(num_non_draft)]
            currency = project_currencies[project_id]
            amount, earned_if_completed = amount_token_choices[
                rng.randrange(num_amount_choices)
            ]
            tokens_earned = earned_if_completed if inv_status == "completed" else zero_dec
            invested_at = BASE_TIME - timedelta(
                days=rng.randint(30, 240), hours=rng.randint(0, 23)
            )
            paid_at = (
                invested_at + timedelta(minutes=5)
                if inv_status in ("completed", "refunded")
                else None
            )
            refunded_at = (
                invested_at + timedelta(days=7) if inv_status == "refunded" else None
            )
            refunded_amount = amount if inv_status == "refunded" else None

            if inv_status == "completed":
                completed_totals[project_id] += amount
                investment_token_credits.append(
                    _TokenMovement(
                        user_id=user_id,
                        tokens=tokens_earned,
                        occurred_at=paid_at or invested_at,
                        source_id=inv_id,
                    )
                )

            yield (
                inv_id,
                user_id,
                project_id,
                amount,
                currency,
                amount,
                currency,
                rate_one,
                tokens_earned,
                inv_status,
                "stripe" if inv_id % 5 != 0 else "wallet",
                f"cs_test_{inv_id:06d}",
                f"pi_test_{inv_id:06d}",
                f"ch_test_{inv_id:06d}" if paid_at else None,
                invested_at,
                paid_at,
                refunded_at,
                refunded_amount,
                f"/contracts/inv-{inv_id:06d}.pdf"
                if inv_status == "completed"
                else None,
                metadata_json,
                invested_at,
                refunded_at or paid_at or invested_at,
            )

    _copy_rows(
        cur,
        "investments",
        (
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
        _investment_rows(),
    )

    # Intentionally desync the first N investable projects (never draft/cancelled)
    desynced_project_ids = set(investable_project_ids[: spec.desynced_project_count])
    project_ids = list(completed_totals.keys())
    stored_amounts = [
        completed_totals[pid] + Decimal("1500.00")
        if pid in desynced_project_ids
        else completed_totals[pid]
        for pid in project_ids
    ]
    cur.execute(
        """
        UPDATE projects AS p
        SET current_amount = v.amount
        FROM unnest(%s::bigint[], %s::numeric[]) AS v(id, amount)
        WHERE p.id = v.id
        """,
        (project_ids, stored_amounts),
    )

    return investment_token_credits


def _seed_events_and_registrations(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> list[_TokenMovement]:
    """Seed events and event_registrations; return token-debit movements."""
    registrable_events: list[_RegistrableEvent] = []
    no_fr_cutoff = spec.event_count - spec.events_without_fr
    max_participants = max(
        80, (spec.event_registration_count // max(1, spec.event_count)) + 50
    )

    num_templates = len(_EVENT_TEMPLATES)

    def _event_rows() -> Iterable[tuple[Any, ...]]:
        for event_id in range(1, spec.event_count + 1):
            tmpl = _EVENT_TEMPLATES[(event_id - 1) % num_templates]
            status = tmpl.status
            currency = tmpl.currency
            token_cost = tmpl.token_cost
            amount = tmpl.amount
            base_day_offset = tmpl.day_offset
            cycle = (event_id - 1) // num_templates
            day_offset = base_day_offset - (cycle * 3) if base_day_offset < 0 else (
                base_day_offset + (cycle * 3) if base_day_offset > 0 else 0
            )
            created_by = ctx.admin_ids[(event_id - 1) % len(ctx.admin_ids)]
            event_date = BASE_TIME + timedelta(days=day_offset)
            created_at = min(
                event_date - timedelta(days=30), BASE_TIME - timedelta(days=15)
            )

            if event_id > no_fr_cutoff:
                title: dict[str, str] = {
                    "en": f"North America Investor Summit #{event_id}",
                    "es": f"Cumbre de Inversores Norteamérica #{event_id}",
                }
                description: dict[str, str] = {
                    "en": "English-only summit description for fallback testing.",
                    "es": "Descripción de la cumbre para pruebas.",
                }
                reviewed = ["en"]
            else:
                title = {
                    "fr": f"Webinaire Crowd-Investing #{event_id}",
                    "en": f"Crowd-Investing Webinar #{event_id}",
                    "es": f"Seminario de Inversión Colectiva #{event_id}",
                }
                description = {
                    "fr": f"Session thématique #{event_id} ({currency}).",
                    "en": f"Thematic session #{event_id} ({currency}).",
                    "es": f"Sesión temática #{event_id} ({currency}).",
                }
                reviewed = ["fr", "en"]

            if status != "draft":
                registrable_events.append(
                    _RegistrableEvent(
                        event_id=event_id,
                        status=status,
                        token_cost=token_cost,
                        amount=amount,
                        event_date=event_date,
                        created_at=created_at,
                    )
                )

            yield (
                event_id,
                created_by,
                _json_str(title),
                _json_str(description),
                event_date,
                60 + (event_id % 3) * 30,
                token_cost,
                amount,
                currency,
                max_participants,
                0,
                f"https://meet.connector360.test/event-{event_id}",
                f"/events/event-{event_id}.jpg",
                status,
                _json_str({"reviewed": reviewed}),
                created_at,
                created_at,
            )

    _copy_rows(
        cur,
        "events",
        (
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
        _event_rows(),
    )

    token_debits: list[_TokenMovement] = []
    reg_counts: dict[int, int] = {eid: 0 for eid in range(1, spec.event_count + 1)}
    num_members = len(ctx.member_ids)
    base_per_event, remainder = divmod(
        spec.event_registration_count, len(registrable_events)
    )
    zero_dec = Decimal("0.00")

    def _registration_rows() -> Iterable[tuple[Any, ...]]:
        reg_id = 0
        for ev_idx, ev in enumerate(registrable_events):
            target_for_event = base_per_event + (1 if ev_idx < remainder else 0)
            used_members: set[int] = set()
            registered_at = max(
                ev.created_at + timedelta(days=1),
                min(ev.event_date - timedelta(days=5), BASE_TIME - timedelta(days=2)),
            )
            for offset in range(target_for_event):
                user_id = ctx.member_ids[(ev.event_id * 3 + offset * 5) % num_members]
                if user_id in used_members:
                    continue
                used_members.add(user_id)
                reg_id += 1
                reg_counts[ev.event_id] += 1

                attended = ev.status in ("completed", "live") and (offset % 3 != 2)
                rating = (
                    rng.randint(3, 5)
                    if (ev.status == "completed" and attended)
                    else None
                )
                feedback = (
                    f"Session très utile (note {rating}/5)."
                    if rating is not None
                    else None
                )

                if ev.token_cost > zero_dec:
                    token_debits.append(
                        _TokenMovement(
                            user_id=user_id,
                            tokens=ev.token_cost,
                            occurred_at=registered_at,
                            source_id=reg_id,
                        )
                    )

                yield (
                    reg_id,
                    user_id,
                    ev.event_id,
                    ev.token_cost,
                    ev.amount,
                    registered_at,
                    attended,
                    feedback,
                    rating,
                    registered_at,
                    registered_at,
                )

    _copy_rows(
        cur,
        "event_registrations",
        (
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
        _registration_rows(),
    )

    event_ids = list(reg_counts.keys())
    counts = [reg_counts[eid] for eid in event_ids]
    cur.execute(
        """
        UPDATE events AS e
        SET current_participants = v.cnt
        FROM unnest(%s::bigint[], %s::integer[]) AS v(id, cnt)
        WHERE e.id = v.id
        """,
        (event_ids, counts),
    )

    return token_debits


def _seed_token_transactions(
    cur: psycopg.Cursor[Any],
    spec: _ProfileSpec,
    ctx: _SeedContext,
    investment_credits: list[_TokenMovement],
    event_debits: list[_TokenMovement],
) -> dict[int, Decimal]:
    """Seed chronological token_transactions and return final wallet token balances."""
    entries: list[_TokenLedgerEntry] = []

    debit_users = {m.user_id for m in event_debits}
    for user_id in range(1, spec.user_count + 1):
        if (
            ctx.user_kyc_status[user_id] == "approved"
            or user_id in debit_users
            or user_id % 4 == 0
        ):
            entries.append(
                _TokenLedgerEntry(
                    occurred_at=BASE_TIME - timedelta(days=280 - (user_id % 20)),
                    user_id=user_id,
                    tx_type="credit",
                    amount=Decimal("150.00"),
                    description="Bonus de bienvenue et vérification profil",
                    reference_type="App\\Models\\User",
                    reference_id=user_id,
                )
            )

    for mov in investment_credits:
        entries.append(
            _TokenLedgerEntry(
                occurred_at=mov.occurred_at,
                user_id=mov.user_id,
                tx_type="credit",
                amount=mov.tokens,
                description=f"Tokens gagnés sur investissement #{mov.source_id}",
                reference_type="App\\Models\\Investment",
                reference_id=mov.source_id,
            )
        )

    for mov in event_debits:
        entries.append(
            _TokenLedgerEntry(
                occurred_at=mov.occurred_at,
                user_id=mov.user_id,
                tx_type="debit",
                amount=mov.tokens,
                description=f"Inscription événement #{mov.source_id}",
                reference_type="App\\Models\\EventRegistration",
                reference_id=mov.source_id,
            )
        )

    entries.sort(
        key=lambda e: (
            e.occurred_at,
            0 if e.tx_type == "credit" else 1,
            e.user_id,
            e.reference_type or "",
            e.reference_id or 0,
        )
    )

    balances: dict[int, Decimal] = {
        uid: Decimal("0.00") for uid in range(1, spec.user_count + 1)
    }
    last_ts: dict[int, datetime] = {}

    def _ledger_rows() -> Iterable[tuple[Any, ...]]:
        tx_id = 0

        def _emit(entry: _TokenLedgerEntry) -> tuple[Any, ...]:
            nonlocal tx_id
            tx_id += 1
            if entry.tx_type == "credit":
                balances[entry.user_id] += entry.amount
            else:
                balances[entry.user_id] -= entry.amount
            last_ts[entry.user_id] = entry.occurred_at
            return (
                tx_id,
                entry.user_id,
                entry.tx_type,
                entry.amount,
                entry.description,
                entry.reference_type,
                entry.reference_id,
                balances[entry.user_id],
                entry.occurred_at,
            )

        for entry in entries:
            if entry.tx_type == "debit" and balances[entry.user_id] < entry.amount:
                prev = last_ts.get(entry.user_id)
                if prev is not None and prev < entry.occurred_at:
                    topup_ts = prev + (entry.occurred_at - prev) / 2
                elif prev is not None:
                    topup_ts = entry.occurred_at
                else:
                    topup_ts = entry.occurred_at - timedelta(seconds=1)
                topup_amount = entry.amount - balances[entry.user_id] + Decimal("50.00")
                yield _emit(
                    _TokenLedgerEntry(
                        occurred_at=topup_ts,
                        user_id=entry.user_id,
                        tx_type="credit",
                        amount=topup_amount,
                        description="Bonus fidélité plateforme",
                        reference_type="App\\Models\\User",
                        reference_id=entry.user_id,
                    )
                )

            yield _emit(entry)

    _copy_rows(
        cur,
        "token_transactions",
        (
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
        _ledger_rows(),
    )

    return balances


def _seed_fiat_transactions(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> None:
    tx_statuses = (
        "completed",
        "completed",
        "completed",
        "pending",
        "processing",
        "failed",
        "refunded",
    )
    payment_methods = ("stripe", "interac", "bank_transfer")
    method_meta = {m: _json_str({"channel": m}) for m in payment_methods}
    amounts = (
        Decimal("150.00"),
        Decimal("500.00"),
        Decimal("1200.00"),
        Decimal("2500.00"),
    )
    buffer_amount = Decimal("500.00")
    num_members = len(ctx.member_ids)
    num_statuses = len(tx_statuses)
    num_methods = len(payment_methods)
    num_amounts = len(amounts)

    def _tx_rows() -> Iterable[tuple[Any, ...]]:
        for tx_id in range(1, spec.fiat_transaction_count + 1):
            user_id = ctx.member_ids[(tx_id - 1) % num_members]
            currency = ctx.user_currencies[user_id]
            tx_type = "deposit" if tx_id % 3 != 0 else "withdrawal"
            status = tx_statuses[(tx_id - 1) % num_statuses]
            method = payment_methods[(tx_id - 1) % num_methods]
            amount = amounts[(tx_id - 1) % num_amounts]
            wallet_id = None if (tx_id % 10 == 0 and method == "stripe") else user_id
            balance_before = amount + buffer_amount if wallet_id is not None else None
            if balance_before is not None and status == "completed":
                delta = amount if tx_type == "deposit" else -amount
                balance_after: Decimal | None = balance_before + delta
            else:
                balance_after = balance_before

            created_at = BASE_TIME - timedelta(days=rng.randint(1, 200))
            completed_at = (
                created_at + timedelta(hours=2)
                if status in ("completed", "refunded")
                else None
            )

            yield (
                tx_id,
                user_id,
                wallet_id,
                tx_type,
                "App\\Models\\Wallet"
                if wallet_id is not None
                else "App\\Models\\Investment",
                wallet_id or ((tx_id % 20) + 1),
                amount,
                currency,
                balance_before,
                balance_after,
                status,
                method,
                f"pay_test_{tx_id:06d}" if method == "stripe" else None,
                f"pi_tx_{tx_id:06d}" if method == "stripe" else None,
                f"/receipts/tx-{tx_id:06d}.pdf" if status == "completed" else None,
                f"{tx_type.title()} fiat #{tx_id} ({currency})",
                method_meta[method],
                completed_at,
                created_at,
                completed_at or created_at,
            )

    _copy_rows(
        cur,
        "transactions",
        (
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
        _tx_rows(),
    )


def _seed_payout_requests(
    cur: psycopg.Cursor[Any],
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> None:
    payout_statuses = ("pending", "approved", "paid", "rejected")
    payout_methods = ("bank_transfer", "interac", "wire")
    num_members = len(ctx.member_ids)
    num_admins = len(ctx.admin_ids)
    num_statuses = len(payout_statuses)
    num_methods = len(payout_methods)

    def _payout_rows() -> Iterable[tuple[Any, ...]]:
        for payout_id in range(1, spec.payout_request_count + 1):
            user_id = ctx.member_ids[(payout_id * 2) % num_members]
            status = payout_statuses[(payout_id - 1) % num_statuses]
            method = payout_methods[(payout_id - 1) % num_methods]
            amount = Decimal(
                str(200 + (((payout_id - 1) % 40) + 1) * 125)
            ).quantize(Decimal("0.01"))
            days_ago = _spread_days_before(
                payout_id, spec.payout_request_count, min_days=3, max_days=90
            )
            created_at = BASE_TIME - timedelta(
                days=days_ago, minutes=(payout_id * 11) % 1440
            )
            processed_by = (
                ctx.admin_ids[(payout_id - 1) % num_admins]
                if status != "pending"
                else None
            )
            processed_at = (
                created_at + timedelta(days=2) if status != "pending" else None
            )
            rejection_reason = (
                "RIB invalide ou nom du titulaire non conforme au dossier KYC."
                if status == "rejected"
                else None
            )
            # Sensitive banking payload: strictly blocked from read-only role (ADR 0002)
            payment_details = _json_str(
                {
                    "bank_name": "Banque Test Nord",
                    "iban": f"FR76300060000112345678{payout_id:05d}",
                    "routing_number": f"021000{payout_id:05d}",
                    "account_holder": f"Titulaire Secret #{user_id}",
                }
            )

            yield (
                payout_id,
                user_id,
                amount,
                status,
                method,
                payment_details,
                processed_by,
                processed_at,
                rejection_reason,
                created_at,
                processed_at or created_at,
            )

    _copy_rows(
        cur,
        "payout_requests",
        (
            "id",
            "user_id",
            "amount",
            "status",
            "payment_method",
            "payment_details",
            "processed_by",
            "processed_at",
            "rejection_reason",
            "created_at",
            "updated_at",
        ),
        _payout_rows(),
    )


def _seed_kyc_documents(
    cur: psycopg.Cursor[Any],
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> int:
    """Seed kyc_documents covering all statuses and user-vs-document status traps; return row count."""
    identity_types = ("cni", "passport", "driving_license")
    num_identity_types = len(identity_types)
    kyc_members = ctx.member_ids[: spec.kyc_member_count]
    num_kyc_members = len(kyc_members)
    num_admins = len(ctx.admin_ids)
    total_docs = 0

    def _kyc_rows() -> Iterable[tuple[Any, ...]]:
        nonlocal total_docs
        doc_id = 0
        for idx, user_id in enumerate(kyc_members):
            user_kyc = ctx.user_kyc_status[user_id]
            identity_type = identity_types[idx % num_identity_types]
            admin_id = ctx.admin_ids[idx % num_admins]
            days_ago = _spread_days_before(
                idx + 1, num_kyc_members, min_days=10, max_days=200
            )
            base_ts = BASE_TIME - timedelta(days=days_ago)

            if user_kyc == "approved":
                specs: list[tuple[str, str | None, str, str | None]] = [
                    ("front", identity_type, "approved", "Pièce lisible et conforme."),
                ]
                if idx % 3 == 0:
                    specs.append(
                        (
                            "proof_of_address",
                            None,
                            "rejected",
                            "Justificatif expiré (> 3 mois).",
                        )
                    )
                else:
                    specs.append(
                        ("selfie", identity_type, "approved", "Concordance faciale OK.")
                    )
            elif user_kyc == "submitted":
                specs = [
                    ("front", identity_type, "approved", "Recto validé."),
                    ("back", identity_type, "pending", None),
                ]
            elif user_kyc == "rejected":
                specs = [
                    ("front", identity_type, "rejected", "Document flou et illisible."),
                ]
            else:
                specs = [
                    ("proof_of_address", None, "pending", None),
                ]

            for offset, (doc_type, id_type, doc_status, comment) in enumerate(specs):
                doc_id += 1
                created_at = base_ts + timedelta(days=offset * 2)
                verified_by = admin_id if doc_status != "pending" else None
                verified_at = (
                    created_at + timedelta(hours=12)
                    if doc_status != "pending"
                    else None
                )
                yield (
                    doc_id,
                    user_id,
                    doc_type,
                    id_type,
                    f"/kyc/user-{user_id}/{doc_type}-{doc_id}.pdf",
                    doc_status,
                    comment,
                    verified_by,
                    verified_at,
                    created_at,
                    verified_at or created_at,
                )
        total_docs = doc_id

    _copy_rows(
        cur,
        "kyc_documents",
        (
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
        _kyc_rows(),
    )
    return total_docs


def _subscription_row(
    *,
    sub_id: int,
    user_id: int,
    status_id: int,
    sub_type: Literal["annual", "lifetime"],
    starts_at: datetime,
    expires_at: datetime | None,
    granted_by: int,
    is_active: bool,
    stripe_session_id: str | None,
    updated_at: datetime,
) -> tuple[Any, ...]:
    return (
        sub_id,
        user_id,
        status_id,
        sub_type,
        starts_at,
        expires_at,
        granted_by,
        is_active,
        stripe_session_id,
        starts_at,
        updated_at,
    )


def _seed_subscriptions(
    cur: psycopg.Cursor[Any],
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> int:
    """Seed user_subscriptions consistent with users.status_id plus historical expired rows."""
    num_admins = len(ctx.admin_ids)
    total_subs = 0

    def _sub_rows() -> Iterable[tuple[Any, ...]]:
        nonlocal total_subs
        sub_id = 0
        history_seeded = 0

        for idx, user_id in enumerate(ctx.member_ids):
            admin_id = ctx.admin_ids[idx % num_admins]
            current_status = ctx.user_status_id[user_id]

            if current_status == 1:
                if idx % 2 == 0:
                    sub_id += 1
                    starts_at = BASE_TIME - timedelta(days=460 + (idx % 120) * 2)
                    expires_at = starts_at + timedelta(days=365)
                    yield _subscription_row(
                        sub_id=sub_id,
                        user_id=user_id,
                        status_id=2,
                        sub_type="annual",
                        starts_at=starts_at,
                        expires_at=expires_at,
                        granted_by=admin_id,
                        is_active=False,
                        stripe_session_id=f"cs_sub_exp_{sub_id:06d}",
                        updated_at=expires_at,
                    )
                continue

            if history_seeded < spec.history_subscription_limit:
                history_seeded += 1
                sub_id += 1
                hist_start = BASE_TIME - timedelta(
                    days=520 + (history_seeded % 120) * 2
                )
                hist_end = hist_start + timedelta(days=365)
                yield _subscription_row(
                    sub_id=sub_id,
                    user_id=user_id,
                    status_id=2,
                    sub_type="annual",
                    starts_at=hist_start,
                    expires_at=hist_end,
                    granted_by=admin_id,
                    is_active=False,
                    stripe_session_id=f"cs_sub_hist_{sub_id:06d}",
                    updated_at=hist_end,
                )

            sub_id += 1
            if current_status in (5, 6):
                starts_at = BASE_TIME - timedelta(days=120 + (idx % 30) * 2)
                yield _subscription_row(
                    sub_id=sub_id,
                    user_id=user_id,
                    status_id=current_status,
                    sub_type="lifetime",
                    starts_at=starts_at,
                    expires_at=None,
                    granted_by=admin_id,
                    is_active=True,
                    stripe_session_id=f"cs_sub_life_{sub_id:06d}" if idx % 2 == 0 else None,
                    updated_at=starts_at,
                )
            else:
                starts_at = BASE_TIME - timedelta(days=100 + (idx % 30) * 2)
                expires_at = starts_at + timedelta(days=365)
                yield _subscription_row(
                    sub_id=sub_id,
                    user_id=user_id,
                    status_id=current_status,
                    sub_type="annual",
                    starts_at=starts_at,
                    expires_at=expires_at,
                    granted_by=admin_id,
                    is_active=True,
                    stripe_session_id=f"cs_sub_act_{sub_id:06d}",
                    updated_at=starts_at,
                )
        total_subs = sub_id

    _copy_rows(
        cur,
        "user_subscriptions",
        (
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
        _sub_rows(),
    )
    return total_subs


def _seed_notifications(
    cur: psycopg.Cursor[Any],
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> None:
    notif_types = ("email", "push", "in_app")
    channels = ("investment", "kyc", "event", "wallet", "system")
    channel_messages = {
        ch: _json_str(
            {
                "fr": f"Mise à jour sur votre espace ({ch}).",
                "en": f"Update in your account ({ch}).",
                "es": f"Actualización en su cuenta ({ch}).",
            }
        )
        for ch in channels
    }
    channel_titles = {ch: ch.title() for ch in channels}
    num_members = len(ctx.member_ids)
    num_types = len(notif_types)
    num_channels = len(channels)

    def _notif_rows() -> Iterable[tuple[Any, ...]]:
        for notif_id in range(1, spec.notification_count + 1):
            user_id = ctx.member_ids[(notif_id - 1) % num_members]
            n_type = notif_types[(notif_id - 1) % num_types]
            channel = channels[(notif_id - 1) % num_channels]
            days_ago = _spread_days_before(
                notif_id, spec.notification_count, min_days=1, max_days=60
            )
            created_at = BASE_TIME - timedelta(
                days=days_ago, minutes=(notif_id * 7) % 1440
            )
            sent_at = created_at + timedelta(minutes=1)
            read_at = created_at + timedelta(hours=3) if notif_id % 2 == 0 else None

            title_json = _json_str(
                {
                    "fr": f"Notification {channel} #{notif_id}",
                    "en": f"{channel_titles[channel]} notification #{notif_id}",
                    "es": f"Notificación {channel} #{notif_id}",
                }
            )
            data_json = _json_str({"ref": notif_id, "channel": channel})

            yield (
                notif_id,
                user_id,
                n_type,
                channel,
                title_json,
                channel_messages[channel],
                data_json,
                sent_at,
                read_at,
                created_at,
            )

    _copy_rows(
        cur,
        "notifications",
        (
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
        _notif_rows(),
    )


def _seed_two_factor_auths(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
    spec: _ProfileSpec,
    ctx: _SeedContext,
) -> None:
    """Seed secret two_factor_auths rows (never readable by the read-only role)."""
    pool = ctx.two_factor_user_ids
    pool_size = len(pool)

    def _tfa_rows() -> Iterable[tuple[Any, ...]]:
        for idx in range(1, spec.two_factor_count + 1):
            user_id = pool[(idx - 1) % pool_size]
            created_at = BASE_TIME - timedelta(hours=(idx % 720) + 1)
            expires_at = created_at + timedelta(minutes=10)
            code = f"{rng.randrange(100000, 999999):06d}"
            yield (
                idx,
                user_id,
                code,
                expires_at,
                idx % 2 == 0,
                idx % 3,
                created_at,
            )

    _copy_rows(
        cur,
        "two_factor_auths",
        ("id", "user_id", "code", "expires_at", "verified", "attempts", "created_at"),
        _tfa_rows(),
    )


def _seed_audit_logs(
    cur: psycopg.Cursor[Any],
    spec: _ProfileSpec,
    ctx: _SeedContext,
    entity_max_ids: dict[str, int],
) -> None:
    audit_actions: tuple[tuple[str, str], ...] = (
        ("user.created", "App\\Models\\User"),
        ("kyc.approved", "App\\Models\\KycDocument"),
        ("investment.completed", "App\\Models\\Investment"),
        ("payout.paid", "App\\Models\\PayoutRequest"),
        ("project.published", "App\\Models\\Project"),
        ("subscription.granted", "App\\Models\\UserSubscription"),
    )
    old_json = _json_str({"status": "pending"})
    new_json = _json_str({"status": "completed"})
    meta_json = _json_str({"source": f"seed_{spec.name}"})
    num_admins = len(ctx.admin_ids)
    num_members = len(ctx.member_ids)
    num_actions = len(audit_actions)

    def _audit_rows() -> Iterable[tuple[Any, ...]]:
        for log_id in range(1, spec.audit_log_count + 1):
            actor_id = (
                ctx.admin_ids[(log_id - 1) % num_admins]
                if log_id % 3 != 0
                else ctx.member_ids[(log_id - 1) % num_members]
            )
            action, entity_type = audit_actions[(log_id - 1) % num_actions]
            entity_id = ((log_id - 1) % entity_max_ids[entity_type]) + 1
            days_ago = _spread_days_before(
                log_id, spec.audit_log_count, min_days=1, max_days=90
            )
            created_at = BASE_TIME - timedelta(
                days=days_ago, minutes=(log_id * 13) % 1440
            )
            ip_addr = (
                f"192.0.2.{10 + (log_id % 240)}"
                if log_id % 5 != 0
                else f"2001:db8::{log_id:x}"
            )
            yield (
                log_id,
                actor_id,
                action,
                entity_type,
                entity_id,
                ip_addr,
                "Mozilla/5.0 (Connector360 SeedClient)",
                old_json,
                new_json,
                meta_json,
                created_at,
            )

    _copy_rows(
        cur,
        "audit_logs",
        (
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
        _audit_rows(),
    )


def seed_database(
    *,
    db: DatabaseConfig,
    profile: SeedProfile = "small",
) -> SeedReport:
    """Create all 18 domain tables, lock down the read-only role, and load deterministic data."""
    if profile not in _PROFILE_SPECS:
        raise ValueError(f"Unsupported seed profile: {profile!r}")
    spec = _PROFILE_SPECS[profile]

    rng = random.Random(SEED_VALUE)

    with psycopg.connect(db.admin_dsn) as conn:
        apply_schema(
            conn,
            readonly_user=db.readonly_user,
            readonly_password=db.readonly_password,
            statement_timeout_ms=db.statement_timeout_ms,
        )

        with conn.cursor() as cur:
            _seed_statuses(cur)
            _seed_gamification_configs(cur)
            ctx = _seed_users_and_profiles(cur, rng, spec)
            investment_credits = _seed_projects_documents_and_investments(
                cur, rng, spec, ctx
            )
            event_debits = _seed_events_and_registrations(cur, rng, spec, ctx)
            token_balances = _seed_token_transactions(
                cur, spec, ctx, investment_credits, event_debits
            )
            _seed_wallets(cur, spec, ctx, token_balances)
            _seed_fiat_transactions(cur, rng, spec, ctx)
            _seed_payout_requests(cur, spec, ctx)
            kyc_count = _seed_kyc_documents(cur, spec, ctx)
            sub_count = _seed_subscriptions(cur, spec, ctx)
            _seed_notifications(cur, spec, ctx)
            _seed_two_factor_auths(cur, rng, spec, ctx)
            _seed_audit_logs(
                cur,
                spec,
                ctx,
                {
                    "App\\Models\\User": spec.user_count,
                    "App\\Models\\KycDocument": kyc_count,
                    "App\\Models\\Investment": spec.investment_count,
                    "App\\Models\\PayoutRequest": spec.payout_request_count,
                    "App\\Models\\Project": spec.project_count,
                    "App\\Models\\UserSubscription": sub_count,
                },
            )

            # Advance sequences to match inserted IDs and refresh planner statistics
            for table in ALL_TABLES:
                cur.execute(
                    sql.SQL(
                        "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                        "COALESCE((SELECT MAX(id) FROM public.{}), 1), true)"
                    ).format(sql.Identifier(table)),
                    (f"public.{table}",),
                )
                cur.execute(sql.SQL("ANALYZE public.{}").format(sql.Identifier(table)))

        conn.commit()
        counts, fingerprints = _compute_table_stats(conn)

    return SeedReport(
        profile=profile,
        table_counts=counts,
        table_fingerprints=fingerprints,
        total_rows=sum(counts.values()),
    )
