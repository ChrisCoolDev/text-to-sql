"""Deterministic seeder for the full 18-table crowd-investing schema."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from text_to_sql.config import DatabaseConfig
from text_to_sql.schema import ALL_TABLES, apply_schema

SEED_VALUE = 20260411
BASE_TIME = datetime(2026, 1, 15, 12, 0, 0, tzinfo=UTC)


@dataclass(frozen=True)
class SeedReport:
    profile: str
    table_counts: dict[str, int]
    table_fingerprints: dict[str, str]
    total_rows: int


@dataclass(frozen=True)
class _SeedContext:
    admin_ids: tuple[int, ...]
    member_ids: tuple[int, ...]
    user_currencies: dict[int, str]
    user_kyc_status: dict[int, str]
    user_status_id: dict[int, int]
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


def _canonical_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return format(value, "f")
    return value


def _compute_table_stats(
    conn: psycopg.Connection[Any],
) -> tuple[dict[str, int], dict[str, str]]:
    counts: dict[str, int] = {}
    fingerprints: dict[str, str] = {}
    with conn.cursor() as cur:
        for table in ALL_TABLES:
            cur.execute(
                sql.SQL("SELECT * FROM public.{} ORDER BY id").format(
                    sql.Identifier(table)
                )
            )
            rows = cur.fetchall()
            counts[table] = len(rows)
            hasher = hashlib.sha256()
            for row in rows:
                encoded = json.dumps(
                    [_canonical_value(cell) for cell in row],
                    sort_keys=True,
                    ensure_ascii=True,
                )
                hasher.update(encoded.encode("utf-8"))
                hasher.update(b"\n")
            fingerprints[table] = hasher.hexdigest()
    return counts, fingerprints


def _seed_statuses(cur: psycopg.Cursor[Any]) -> None:
    created_at = BASE_TIME - timedelta(days=400)
    for st in _STATUS_FIXTURES:
        cur.execute(
            """
            INSERT INTO statuses (
                id, name, min_tokens, badge_img_url, benefits_description,
                color, rank, annual_price, lifetime_price, is_lifetime,
                priority_level, created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s
            )
            """,
            (
                st["id"],
                Jsonb(st["name"]),
                st["min_tokens"],
                st["badge_img_url"],
                Jsonb(st["benefits_description"]),
                st["color"],
                st["rank"],
                st["annual_price"],
                st["lifetime_price"],
                st["is_lifetime"],
                st["priority_level"],
                created_at,
                created_at,
            ),
        )


def _seed_gamification_configs(cur: psycopg.Cursor[Any]) -> None:
    created_at = BASE_TIME - timedelta(days=400)
    for cfg_id, cfg in enumerate(_GAMIFICATION_CONFIGS, start=1):
        cur.execute(
            """
            INSERT INTO gamification_configs (
                id, key, value, description, created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                cfg_id,
                cfg["key"],
                cfg["value"],
                Jsonb(cfg["description"]),
                created_at,
                created_at,
            ),
        )


def _seed_users_profiles_wallets(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
) -> _SeedContext:
    admin_ids: list[int] = []
    member_ids: list[int] = []
    user_currencies: dict[int, str] = {}
    user_kyc_status: dict[int, str] = {}
    user_status_id: dict[int, int] = {}
    two_factor_user_ids: list[int] = []

    kyc_pool = (
        "approved",
        "approved",
        "approved",
        "submitted",
        "pending",
        "rejected",
    )

    for user_id in range(1, 61):
        is_admin = user_id <= 5
        role = "admin" if is_admin else "member"
        if is_admin:
            admin_ids.append(user_id)
            status_id = 6
            is_active = True
            kyc_status = "approved"
            is_lifetime = True
        else:
            member_ids.append(user_id)
            status_id = rng.choices(
                [1, 2, 3, 4, 5, 6], weights=[30, 22, 18, 12, 10, 8], k=1
            )[0]
            is_active = user_id > 13
            kyc_status = kyc_pool[(user_id - 6) % len(kyc_pool)]
            is_lifetime = status_id in (5, 6)

        country, city, locale, wallet_currency = _COUNTRIES_CITIES[
            (user_id - 1) % len(_COUNTRIES_CITIES)
        ]
        user_currencies[user_id] = wallet_currency
        user_kyc_status[user_id] = kyc_status
        user_status_id[user_id] = status_id

        created_at = BASE_TIME - timedelta(days=360 - user_id * 4)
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
            else f"member{user_id:03d}@connector360.test"
        )
        password_hash = f"$2y$12$seededsecretpasswordhash{user_id:04d}abcdef"
        remember_token = f"tok_{user_id:04d}_{rng.randrange(10**8):08d}"

        cur.execute(
            """
            INSERT INTO users (
                id, email, password, must_change_password, is_active, role,
                status_id, is_lifetime_member, lifetime_granted_at,
                kyc_status, preferred_locale, two_factor_enabled,
                email_verified_at, remember_token, created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s
            )
            """,
            (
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
            ),
        )

        first_name = _FIRST_NAMES[(user_id - 1) % len(_FIRST_NAMES)]
        last_name = _LAST_NAMES[(user_id * 3) % len(_LAST_NAMES)]
        birth_date = date(
            1975 + (user_id % 25), (user_id % 12) + 1, (user_id % 27) + 1
        )
        cur.execute(
            """
            INSERT INTO profiles (
                id, user_id, first_name, last_name, phone, address,
                city, country, nationality, birth_date, avatar_url,
                created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s
            )
            """,
            (
                user_id,
                user_id,
                first_name,
                last_name,
                f"+1514555{user_id:04d}",
                f"{100 + user_id} Rue Principale",
                city,
                country,
                country,
                birth_date,
                f"/avatars/user-{user_id}.png",
                created_at,
                created_at,
            ),
        )

        # Fiat balance distinct from token_balance (tokens finalized after ledger seeding)
        fiat_balance = (
            Decimal("0.00")
            if user_id % 10 == 0
            else Decimal(str(250 + (user_id * 175) % 4500)).quantize(Decimal("0.01"))
        )
        is_locked = user_id in (11, 22, 33)
        cur.execute(
            """
            INSERT INTO wallets (
                id, user_id, balance, token_balance, currency, is_locked,
                created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                user_id,
                fiat_balance,
                Decimal("0.00"),
                wallet_currency,
                is_locked,
                created_at,
                created_at,
            ),
        )

    return _SeedContext(
        admin_ids=tuple(admin_ids),
        member_ids=tuple(member_ids),
        user_currencies=user_currencies,
        user_kyc_status=user_kyc_status,
        user_status_id=user_status_id,
        two_factor_user_ids=tuple(two_factor_user_ids),
    )


def _seed_projects_documents_and_investments(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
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
    investable_project_ids: list[int] = []
    non_draft_project_ids: list[int] = []

    for project_id in range(1, 25):
        category = categories[(project_id - 1) % len(categories)]
        status = project_statuses[(project_id - 1) % len(project_statuses)]
        currency = currencies[(project_id - 1) % len(currencies)]
        project_currencies[project_id] = currency
        if status not in ("draft", "cancelled"):
            investable_project_ids.append(project_id)
        if status != "draft":
            non_draft_project_ids.append(project_id)

        target_amount = Decimal(str(50000 + project_id * 15000)).quantize(
            Decimal("0.01")
        )
        min_investment = (
            Decimal("250.00") if project_id % 2 == 0 else Decimal("100.00")
        )
        expected_return = Decimal(f"{6.5 + (project_id % 7) * 1.25:.2f}")
        created_by = ctx.admin_ids[(project_id - 1) % len(ctx.admin_ids)]
        proposed_by = (
            ctx.member_ids[(project_id - 1) % 15] if project_id % 3 == 0 else None
        )
        start_dt = date(2025, 2, 1) + timedelta(days=project_id * 10)
        end_dt = start_dt + timedelta(days=120)
        completed_at = end_dt if status == "completed" else None
        created_at = BASE_TIME - timedelta(days=300 - project_id * 8)

        # Projects 22, 23, 24 intentionally omit 'fr' to test JSONB fallback to 'en'
        if project_id >= 22:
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

        cur.execute(
            """
            INSERT INTO projects (
                id, proposed_by_user_id, proposal_currency, created_by,
                title, description, category, country, target_amount, currency,
                current_amount, min_investment, expected_return, status,
                start_date, end_date, images, completed_at, completion_notes,
                translation_metadata, needs_translation, source_locale,
                created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s,
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s
            )
            """,
            (
                project_id,
                proposed_by,
                currency if proposed_by is not None else None,
                created_by,
                Jsonb(title),
                Jsonb(description),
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
                Jsonb([f"/projects/{project_id}/cover.jpg"]),
                completed_at,
                "Clôture validée" if completed_at else None,
                Jsonb({"reviewed": [source_locale]}),
                needs_translation,
                source_locale,
                created_at,
                created_at,
            ),
        )

        doc_type = doc_types[(project_id - 1) % len(doc_types)]
        doc_title = {
            "fr": f"Dossier {doc_type} - Projet #{project_id}",
            "en": f"{doc_type.replace('_', ' ').title()} - Project #{project_id}",
            "es": f"Documento {doc_type} - Proyecto #{project_id}",
        }
        cur.execute(
            """
            INSERT INTO project_documents (
                id, project_id, title, type, file_path, is_public, uploaded_by,
                created_at, updated_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                project_id,
                project_id,
                Jsonb(doc_title),
                doc_type,
                f"/projects/{project_id}/{doc_type}.pdf",
                project_id % 2 == 0,
                created_by,
                created_at + timedelta(days=1),
                created_at + timedelta(days=1),
            ),
        )

    # Investments (120 rows across first 45 members; last 10 members remain non-investors)
    investing_members = ctx.member_ids[:45]
    inv_statuses = (
        ["completed"] * 84
        + ["pending"] * 12
        + ["cancelled"] * 12
        + ["refunded"] * 12
    )
    rng.shuffle(inv_statuses)

    completed_totals: dict[int, Decimal] = {
        pid: Decimal("0.00") for pid in range(1, 25)
    }
    amount_choices = (
        Decimal("250.00"),
        Decimal("500.00"),
        Decimal("1000.00"),
        Decimal("2500.00"),
        Decimal("5000.00"),
    )
    investment_token_credits: list[_TokenMovement] = []

    for inv_id, inv_status in enumerate(inv_statuses, start=1):
        user_id = investing_members[rng.randrange(len(investing_members))]
        project_pool = (
            investable_project_ids
            if inv_status in ("completed", "pending")
            else non_draft_project_ids
        )
        project_id = project_pool[rng.randrange(len(project_pool))]
        currency = project_currencies[project_id]
        amount = amount_choices[rng.randrange(len(amount_choices))]
        tokens_earned = (
            (amount / Decimal("10")).quantize(Decimal("0.01"))
            if inv_status == "completed"
            else Decimal("0.00")
        )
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

        cur.execute(
            """
            INSERT INTO investments (
                id, user_id, project_id, amount, currency,
                original_amount, original_currency, exchange_rate,
                tokens_earned, status, payment_method,
                stripe_checkout_session_id, stripe_payment_intent_id,
                stripe_charge_id, invested_at, paid_at,
                refunded_at, refunded_amount, contract_path, metadata,
                created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s,
                %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s
            )
            """,
            (
                inv_id,
                user_id,
                project_id,
                amount,
                currency,
                amount,
                currency,
                Decimal("1.000000"),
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
                Jsonb({"source": "seed_small"}),
                invested_at,
                refunded_at or paid_at or invested_at,
            ),
        )

    # Intentionally desync projects 1..4 current_amount vs completed investment totals
    for project_id, completed_sum in completed_totals.items():
        stored_amount = (
            completed_sum + Decimal("1500.00") if project_id <= 4 else completed_sum
        )
        cur.execute(
            "UPDATE projects SET current_amount = %s WHERE id = %s",
            (stored_amount, project_id),
        )

    return investment_token_credits


def _seed_events_and_registrations(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
    ctx: _SeedContext,
) -> list[_TokenMovement]:
    """Seed events and event_registrations; return token-debit movements."""
    event_specs: tuple[tuple[str, str, Decimal, Decimal | None, int], ...] = (
        ("completed", "CAD", Decimal("50.00"), None, -90),
        ("completed", "EUR", Decimal("0.00"), Decimal("35.00"), -70),
        ("completed", "USD", Decimal("40.00"), Decimal("20.00"), -50),
        ("completed", "CAD", Decimal("0.00"), None, -35),
        ("live", "EUR", Decimal("30.00"), None, 0),
        ("upcoming", "USD", Decimal("0.00"), Decimal("45.00"), 10),
        ("upcoming", "CAD", Decimal("60.00"), Decimal("25.00"), 20),
        ("upcoming", "EUR", Decimal("20.00"), None, 30),
        ("upcoming", "USD", Decimal("0.00"), None, 40),
        ("cancelled", "CAD", Decimal("50.00"), Decimal("30.00"), -15),
        ("draft", "EUR", Decimal("0.00"), Decimal("50.00"), 60),
        ("upcoming", "USD", Decimal("25.00"), None, 25),
    )

    registrable_events: list[_RegistrableEvent] = []

    for event_id, (status, currency, token_cost, amount, day_offset) in enumerate(
        event_specs, start=1
    ):
        created_by = ctx.admin_ids[(event_id - 1) % len(ctx.admin_ids)]
        event_date = BASE_TIME + timedelta(days=day_offset)
        # Always created before BASE_TIME and before any registration
        created_at = min(event_date - timedelta(days=30), BASE_TIME - timedelta(days=15))

        # Event 12 intentionally omits 'fr' to cover multilingual JSONB fallback on events
        if event_id == 12:
            title: dict[str, str] = {
                "en": "North America Investor Summit #12",
                "es": "Cumbre de Inversores Norteamérica #12",
            }
            description: dict[str, str] = {
                "en": "English-only summit description for fallback testing.",
                "es": "Descripción de la cumbre para pruebas.",
            }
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

        cur.execute(
            """
            INSERT INTO events (
                id, created_by, title, description, event_date, duration_minutes,
                token_cost, amount, currency, max_participants, current_participants,
                meeting_link, img_path, status, translation_metadata,
                created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s
            )
            """,
            (
                event_id,
                created_by,
                Jsonb(title),
                Jsonb(description),
                event_date,
                60 + (event_id % 3) * 30,
                token_cost,
                amount,
                currency,
                80,
                0,
                f"https://meet.connector360.test/event-{event_id}",
                f"/events/event-{event_id}.jpg",
                status,
                Jsonb({"reviewed": ["en"] if event_id == 12 else ["fr", "en"]}),
                created_at,
                created_at,
            ),
        )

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

    # 36 unique (user_id, event_id) registrations across non-draft events
    token_debits: list[_TokenMovement] = []
    reg_counts: dict[int, int] = {eid: 0 for eid in range(1, 13)}
    used_pairs: set[tuple[int, int]] = set()
    reg_id = 0

    for ev in registrable_events:
        target_for_event = 4 if ev.event_id <= 3 else 3
        for offset in range(target_for_event):
            if reg_id >= 36:
                break
            user_id = ctx.member_ids[(ev.event_id * 3 + offset * 5) % len(ctx.member_ids)]
            if (user_id, ev.event_id) in used_pairs:
                continue
            used_pairs.add((user_id, ev.event_id))
            reg_id += 1
            reg_counts[ev.event_id] += 1

            registered_at = max(
                ev.created_at + timedelta(days=1),
                min(ev.event_date - timedelta(days=5), BASE_TIME - timedelta(days=2)),
            )
            attended = ev.status in ("completed", "live") and (offset % 3 != 2)
            rating = rng.randint(3, 5) if (ev.status == "completed" and attended) else None
            feedback = (
                f"Session très utile (note {rating}/5)."
                if rating is not None
                else None
            )

            cur.execute(
                """
                INSERT INTO event_registrations (
                    id, user_id, event_id, tokens_spent, amount_spent,
                    registered_at, attended, feedback, rating,
                    created_at, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s
                )
                """,
                (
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
                ),
            )

            if ev.token_cost > Decimal("0.00"):
                token_debits.append(
                    _TokenMovement(
                        user_id=user_id,
                        tokens=ev.token_cost,
                        occurred_at=registered_at,
                        source_id=reg_id,
                    )
                )

    for event_id, count in reg_counts.items():
        cur.execute(
            "UPDATE events SET current_participants = %s WHERE id = %s",
            (count, event_id),
        )

    return token_debits


def _seed_token_transactions(
    cur: psycopg.Cursor[Any],
    ctx: _SeedContext,
    investment_credits: list[_TokenMovement],
    event_debits: list[_TokenMovement],
) -> None:
    """Seed chronological token_transactions and synchronize wallets.token_balance."""
    entries: list[_TokenLedgerEntry] = []

    # Every user who receives a debit or has approved KYC starts with a welcome credit
    # well before any investment or registration so running balances stay non-negative
    # and strictly chronological.
    debit_users = {m.user_id for m in event_debits}
    for user_id in range(1, 61):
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
        key=lambda e: (e.occurred_at, 0 if e.tx_type == "credit" else 1, e.user_id)
    )

    balances: dict[int, Decimal] = {uid: Decimal("0.00") for uid in range(1, 61)}
    last_ts: dict[int, datetime] = {}
    tx_id = 0

    def _record(entry: _TokenLedgerEntry) -> None:
        nonlocal tx_id
        tx_id += 1
        if entry.tx_type == "credit":
            balances[entry.user_id] += entry.amount
        else:
            balances[entry.user_id] -= entry.amount
        last_ts[entry.user_id] = entry.occurred_at
        cur.execute(
            """
            INSERT INTO token_transactions (
                id, user_id, type, amount, description,
                reference_type, reference_id, balance_after, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                tx_id,
                entry.user_id,
                entry.tx_type,
                entry.amount,
                entry.description,
                entry.reference_type,
                entry.reference_id,
                balances[entry.user_id],
                entry.occurred_at,
            ),
        )

    for entry in entries:
        if entry.tx_type == "debit" and balances[entry.user_id] < entry.amount:
            prev = last_ts.get(entry.user_id)
            topup_ts = (
                prev + (entry.occurred_at - prev) / 2
                if prev is not None and prev < entry.occurred_at
                else entry.occurred_at - timedelta(seconds=1)
            )
            _record(
                _TokenLedgerEntry(
                    occurred_at=topup_ts,
                    user_id=entry.user_id,
                    tx_type="credit",
                    amount=entry.amount - balances[entry.user_id] + Decimal("50.00"),
                    description="Bonus fidélité plateforme",
                    reference_type="App\\Models\\User",
                    reference_id=entry.user_id,
                )
            )
        _record(entry)

    for user_id, final_tokens in balances.items():
        cur.execute(
            "UPDATE wallets SET token_balance = %s WHERE user_id = %s",
            (final_tokens, user_id),
        )


def _seed_fiat_transactions(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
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
    amounts = (Decimal("150.00"), Decimal("500.00"), Decimal("1200.00"), Decimal("2500.00"))

    for tx_id in range(1, 61):
        user_id = ctx.member_ids[(tx_id - 1) % len(ctx.member_ids)]
        currency = ctx.user_currencies[user_id]
        tx_type = "deposit" if tx_id % 3 != 0 else "withdrawal"
        status = tx_statuses[(tx_id - 1) % len(tx_statuses)]
        method = payment_methods[(tx_id - 1) % len(payment_methods)]
        amount = amounts[(tx_id - 1) % len(amounts)]
        wallet_id = None if (tx_id % 10 == 0 and method == "stripe") else user_id
        balance_before = (
            amount + Decimal("500.00") if wallet_id is not None else None
        )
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

        cur.execute(
            """
            INSERT INTO transactions (
                id, user_id, wallet_id, type, reference_type, reference_id,
                amount, currency, balance_before, balance_after, status,
                payment_method, stripe_payment_id, stripe_payment_intent,
                receipt_path, description, metadata, completed_at,
                created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s, %s, %s,
                %s, %s
            )
            """,
            (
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
                Jsonb({"channel": method}),
                completed_at,
                created_at,
                completed_at or created_at,
            ),
        )


def _seed_payout_requests(
    cur: psycopg.Cursor[Any],
    ctx: _SeedContext,
) -> None:
    payout_statuses = ("pending", "approved", "paid", "rejected")
    payout_methods = ("bank_transfer", "interac", "wire")
    for payout_id in range(1, 21):
        user_id = ctx.member_ids[(payout_id * 2) % len(ctx.member_ids)]
        status = payout_statuses[(payout_id - 1) % len(payout_statuses)]
        method = payout_methods[(payout_id - 1) % len(payout_methods)]
        amount = Decimal(str(200 + payout_id * 125)).quantize(Decimal("0.01"))
        created_at = BASE_TIME - timedelta(days=90 - payout_id * 3)
        processed_by = (
            ctx.admin_ids[(payout_id - 1) % len(ctx.admin_ids)]
            if status != "pending"
            else None
        )
        processed_at = created_at + timedelta(days=2) if status != "pending" else None
        rejection_reason = (
            "RIB invalide ou nom du titulaire non conforme au dossier KYC."
            if status == "rejected"
            else None
        )
        # Sensitive banking payload: strictly blocked from read-only role (ADR 0002)
        payment_details = {
            "bank_name": "Banque Test Nord",
            "iban": f"FR7630006000011234567890{payout_id:03d}",
            "routing_number": f"021000{payout_id:03d}",
            "account_holder": f"Titulaire Secret #{user_id}",
        }

        cur.execute(
            """
            INSERT INTO payout_requests (
                id, user_id, amount, status, payment_method, payment_details,
                processed_by, processed_at, rejection_reason,
                created_at, updated_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s,
                %s, %s, %s,
                %s, %s
            )
            """,
            (
                payout_id,
                user_id,
                amount,
                status,
                method,
                Jsonb(payment_details),
                processed_by,
                processed_at,
                rejection_reason,
                created_at,
                processed_at or created_at,
            ),
        )


def _seed_kyc_documents(cur: psycopg.Cursor[Any], ctx: _SeedContext) -> None:
    """Seed kyc_documents covering all statuses and user-vs-document status traps."""
    identity_types = ("cni", "passport", "driving_license")
    doc_id = 0

    for idx, user_id in enumerate(ctx.member_ids[:25]):
        user_kyc = ctx.user_kyc_status[user_id]
        identity_type = identity_types[idx % len(identity_types)]
        admin_id = ctx.admin_ids[idx % len(ctx.admin_ids)]
        base_ts = BASE_TIME - timedelta(days=200 - idx * 5)

        if user_kyc == "approved":
            # Include some approved users who had an earlier rejected document (glossary trap)
            specs: list[tuple[str, str | None, str, str | None]] = [
                ("front", identity_type, "approved", "Pièce lisible et conforme."),
            ]
            if idx % 3 == 0:
                specs.append(
                    ("proof_of_address", None, "rejected", "Justificatif expiré (> 3 mois).")
                )
            else:
                specs.append(("selfie", identity_type, "approved", "Concordance faciale OK."))
        elif user_kyc == "submitted":
            # User still 'submitted' globally while first doc is already 'approved' and second 'pending'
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
                created_at + timedelta(hours=12) if doc_status != "pending" else None
            )
            cur.execute(
                """
                INSERT INTO kyc_documents (
                    id, user_id, document_type, identity_type, file_path,
                    status, admin_comment, verified_by, verified_at,
                    created_at, updated_at
                ) VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s,
                    %s, %s
                )
                """,
                (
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
                ),
            )


def _insert_subscription(
    cur: psycopg.Cursor[Any],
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
) -> None:
    cur.execute(
        """
        INSERT INTO user_subscriptions (
            id, user_id, status_id, type, starts_at, expires_at,
            granted_by, is_active, stripe_session_id,
            created_at, updated_at
        ) VALUES (
            %s, %s, %s, %s, %s, %s,
            %s, %s, %s,
            %s, %s
        )
        """,
        (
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
        ),
    )


def _seed_subscriptions(cur: psycopg.Cursor[Any], ctx: _SeedContext) -> None:
    """Seed user_subscriptions consistent with users.status_id plus historical expired rows."""
    sub_id = 0
    history_seeded = 0

    for idx, user_id in enumerate(ctx.member_ids):
        admin_id = ctx.admin_ids[idx % len(ctx.admin_ids)]
        current_status = ctx.user_status_id[user_id]

        # Bronze members (free tier): give half of them an expired historical annual
        # subscription to explain why they have no active paid subscription.
        if current_status == 1:
            if idx % 2 == 0:
                sub_id += 1
                starts_at = BASE_TIME - timedelta(days=460 + idx * 2)
                expires_at = starts_at + timedelta(days=365)
                _insert_subscription(
                    cur,
                    sub_id=sub_id,
                    user_id=user_id,
                    status_id=2,
                    sub_type="annual",
                    starts_at=starts_at,
                    expires_at=expires_at,
                    granted_by=admin_id,
                    is_active=False,
                    stripe_session_id=f"cs_sub_exp_{sub_id:05d}",
                    updated_at=expires_at,
                )
            continue

        # Give the first 10 paid/lifetime members a prior expired annual subscription
        # so user_subscriptions history intentionally differs from current users.status_id.
        if history_seeded < 10:
            history_seeded += 1
            sub_id += 1
            hist_start = BASE_TIME - timedelta(days=520 + history_seeded * 5)
            hist_end = hist_start + timedelta(days=365)
            _insert_subscription(
                cur,
                sub_id=sub_id,
                user_id=user_id,
                status_id=2,
                sub_type="annual",
                starts_at=hist_start,
                expires_at=hist_end,
                granted_by=admin_id,
                is_active=False,
                stripe_session_id=f"cs_sub_hist_{sub_id:05d}",
                updated_at=hist_end,
            )

        sub_id += 1
        if current_status in (5, 6):
            starts_at = BASE_TIME - timedelta(days=120 + (idx % 30) * 2)
            _insert_subscription(
                cur,
                sub_id=sub_id,
                user_id=user_id,
                status_id=current_status,
                sub_type="lifetime",
                starts_at=starts_at,
                expires_at=None,
                granted_by=admin_id,
                is_active=True,
                stripe_session_id=f"cs_sub_life_{sub_id:05d}" if idx % 2 == 0 else None,
                updated_at=starts_at,
            )
        else:
            starts_at = BASE_TIME - timedelta(days=100 + (idx % 30) * 2)
            expires_at = starts_at + timedelta(days=365)
            _insert_subscription(
                cur,
                sub_id=sub_id,
                user_id=user_id,
                status_id=current_status,
                sub_type="annual",
                starts_at=starts_at,
                expires_at=expires_at,
                granted_by=admin_id,
                is_active=True,
                stripe_session_id=f"cs_sub_act_{sub_id:05d}",
                updated_at=starts_at,
            )


def _seed_notifications(cur: psycopg.Cursor[Any], ctx: _SeedContext) -> None:
    notif_types = ("email", "push", "in_app")
    channels = ("investment", "kyc", "event", "wallet", "system")

    for notif_id in range(1, 41):
        user_id = ctx.member_ids[(notif_id - 1) % len(ctx.member_ids)]
        n_type = notif_types[(notif_id - 1) % len(notif_types)]
        channel = channels[(notif_id - 1) % len(channels)]
        created_at = BASE_TIME - timedelta(days=60 - notif_id)
        sent_at = created_at + timedelta(minutes=1)
        read_at = created_at + timedelta(hours=3) if notif_id % 2 == 0 else None

        cur.execute(
            """
            INSERT INTO notifications (
                id, user_id, type, channel, title, message, data,
                sent_at, read_at, created_at
            ) VALUES (
                %s, %s, %s, %s, %s, %s, %s,
                %s, %s, %s
            )
            """,
            (
                notif_id,
                user_id,
                n_type,
                channel,
                Jsonb(
                    {
                        "fr": f"Notification {channel} #{notif_id}",
                        "en": f"{channel.title()} notification #{notif_id}",
                        "es": f"Notificación {channel} #{notif_id}",
                    }
                ),
                Jsonb(
                    {
                        "fr": f"Mise à jour sur votre espace ({channel}).",
                        "en": f"Update in your account ({channel}).",
                        "es": f"Actualización en su cuenta ({channel}).",
                    }
                ),
                Jsonb({"ref": notif_id, "channel": channel}),
                sent_at,
                read_at,
                created_at,
            ),
        )


def _seed_two_factor_auths(
    cur: psycopg.Cursor[Any],
    rng: random.Random,
    ctx: _SeedContext,
) -> None:
    """Seed secret two_factor_auths rows (never readable by the read-only role)."""
    for idx, user_id in enumerate(ctx.two_factor_user_ids[:15], start=1):
        created_at = BASE_TIME - timedelta(hours=idx * 6)
        expires_at = created_at + timedelta(minutes=10)
        code = f"{rng.randrange(100000, 999999):06d}"
        cur.execute(
            """
            INSERT INTO two_factor_auths (
                id, user_id, code, expires_at, verified, attempts, created_at
            ) VALUES (%s, %s, %s, %s, %s, %s, %s)
            """,
            (
                idx,
                user_id,
                code,
                expires_at,
                idx % 2 == 0,
                idx % 3,
                created_at,
            ),
        )


def _seed_audit_logs(cur: psycopg.Cursor[Any], ctx: _SeedContext) -> None:
    audit_actions: tuple[tuple[str, str], ...] = (
        ("user.created", "App\\Models\\User"),
        ("kyc.approved", "App\\Models\\KycDocument"),
        ("investment.completed", "App\\Models\\Investment"),
        ("payout.paid", "App\\Models\\PayoutRequest"),
        ("project.published", "App\\Models\\Project"),
        ("subscription.granted", "App\\Models\\UserSubscription"),
    )
    for log_id in range(1, 31):
        actor_id = (
            ctx.admin_ids[(log_id - 1) % len(ctx.admin_ids)]
            if log_id % 3 != 0
            else ctx.member_ids[(log_id - 1) % len(ctx.member_ids)]
        )
        action, entity_type = audit_actions[(log_id - 1) % len(audit_actions)]
        created_at = BASE_TIME - timedelta(days=90 - log_id * 2)
        ip_addr = (
            f"192.0.2.{10 + log_id}" if log_id % 5 != 0 else f"2001:db8::{log_id:x}"
        )

        cur.execute(
            """
            INSERT INTO audit_logs (
                id, user_id, action, entity_type, entity_id,
                ip_address, user_agent, old_values, new_values, metadata,
                created_at
            ) VALUES (
                %s, %s, %s, %s, %s,
                %s, %s, %s, %s, %s,
                %s
            )
            """,
            (
                log_id,
                actor_id,
                action,
                entity_type,
                log_id,
                ip_addr,
                "Mozilla/5.0 (Connector360 SeedClient)",
                Jsonb({"status": "pending"}),
                Jsonb({"status": "completed"}),
                Jsonb({"source": "seed_small"}),
                created_at,
            ),
        )


def seed_database(
    *,
    db: DatabaseConfig,
    profile: Literal["small"] = "small",
) -> SeedReport:
    """Create all 18 domain tables, lock down the read-only role, and load deterministic data."""
    if profile != "small":
        raise ValueError(f"Unsupported seed profile: {profile!r}")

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
            ctx = _seed_users_profiles_wallets(cur, rng)
            investment_credits = _seed_projects_documents_and_investments(cur, rng, ctx)
            event_debits = _seed_events_and_registrations(cur, rng, ctx)
            _seed_token_transactions(cur, ctx, investment_credits, event_debits)
            _seed_fiat_transactions(cur, rng, ctx)
            _seed_payout_requests(cur, ctx)
            _seed_kyc_documents(cur, ctx)
            _seed_subscriptions(cur, ctx)
            _seed_notifications(cur, ctx)
            _seed_two_factor_auths(cur, rng, ctx)
            _seed_audit_logs(cur, ctx)

            # Advance sequences to match inserted IDs
            for table in ALL_TABLES:
                cur.execute(
                    sql.SQL(
                        "SELECT setval(pg_get_serial_sequence(%s, 'id'), "
                        "COALESCE((SELECT MAX(id) FROM public.{}), 1), true)"
                    ).format(sql.Identifier(table)),
                    (f"public.{table}",),
                )

        conn.commit()
        counts, fingerprints = _compute_table_stats(conn)

    return SeedReport(
        profile=profile,
        table_counts=counts,
        table_fingerprints=fingerprints,
        total_rows=sum(counts.values()),
    )
