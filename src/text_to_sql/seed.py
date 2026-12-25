"""Deterministic seeder for the 5-table core crowd-investing schema."""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Literal

import psycopg
from psycopg import sql
from psycopg.types.json import Jsonb

from text_to_sql.config import DatabaseConfig
from text_to_sql.schema import CORE_TABLES, apply_core_schema

SEED_VALUE = 20260411
BASE_TIME = datetime(2026, 1, 15, 12, 0, 0, tzinfo=timezone.utc)


@dataclass(frozen=True)
class SeedReport:
    profile: str
    table_counts: dict[str, int]
    table_fingerprints: dict[str, str]
    total_rows: int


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
_COUNTRIES_CITIES: tuple[tuple[str, str, str], ...] = (
    ("CA", "Montreal", "fr"),
    ("CA", "Toronto", "en"),
    ("FR", "Paris", "fr"),
    ("FR", "Lyon", "fr"),
    ("US", "New York", "en"),
    ("SN", "Dakar", "fr"),
    ("CI", "Abidjan", "fr"),
    ("ES", "Madrid", "es"),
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
        for table in CORE_TABLES:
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


def seed_database(
    *,
    db: DatabaseConfig,
    profile: Literal["small"] = "small",
) -> SeedReport:
    """Create the 5 core tables, lock down the read-only role, and load deterministic data."""
    if profile != "small":
        raise ValueError(f"Unsupported seed profile for core schema: {profile!r}")

    rng = random.Random(SEED_VALUE)

    with psycopg.connect(db.admin_dsn) as conn:
        apply_core_schema(
            conn,
            readonly_user=db.readonly_user,
            readonly_password=db.readonly_password,
            statement_timeout_ms=db.statement_timeout_ms,
        )

        with conn.cursor() as cur:
            # 1. Statuses (6 Paliers d'adhésion)
            for st in _STATUS_FIXTURES:
                created_at = BASE_TIME - timedelta(days=400)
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

            # 2. Users (5 admins + 55 members = 60 users) & 3. Profiles (60)
            admin_ids: list[int] = []
            member_ids: list[int] = []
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

                country, city, locale = _COUNTRIES_CITIES[
                    (user_id - 1) % len(_COUNTRIES_CITIES)
                ]
                created_at = BASE_TIME - timedelta(days=360 - user_id * 4)
                lifetime_granted_at = (
                    created_at + timedelta(days=10) if is_lifetime else None
                )
                email_verified_at = (
                    created_at + timedelta(hours=2) if is_active else None
                )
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
                        user_id % 3 == 0,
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

            # 4. Projects (24 projects covering categories, statuses, currencies, JSONB fallback)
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
                created_by = admin_ids[(project_id - 1) % len(admin_ids)]
                proposed_by = (
                    member_ids[(project_id - 1) % 15] if project_id % 3 == 0 else None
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

            # 5. Investments (350 rows across first 45 members; last 10 members never invest)
            investing_members = member_ids[:45]
            inv_statuses = (
                ["completed"] * 245
                + ["pending"] * 35
                + ["cancelled"] * 35
                + ["refunded"] * 35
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

            for inv_id, inv_status in enumerate(inv_statuses, start=1):
                user_id = investing_members[rng.randrange(len(investing_members))]
                # Draft projects never receive investments; cancelled projects only get cancelled/refunded.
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
                    days=rng.randint(1, 240), hours=rng.randint(0, 23)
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

            # Set projects.current_amount, intentionally desyncing projects 1..4 (glossary trap)
            for project_id, completed_sum in completed_totals.items():
                stored_amount = (
                    completed_sum + Decimal("1500.00")
                    if project_id <= 4
                    else completed_sum
                )
                cur.execute(
                    "UPDATE projects SET current_amount = %s WHERE id = %s",
                    (stored_amount, project_id),
                )

            # Advance sequences to match inserted IDs
            for table in CORE_TABLES:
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
