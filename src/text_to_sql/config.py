"""Application configuration loaded from environment variables and optional .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import quote_plus

from dotenv import load_dotenv

DEFAULT_STATEMENT_TIMEOUT_MS = 5000
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"


@dataclass(frozen=True)
class DatabaseConfig:
    admin_dsn: str
    readonly_dsn: str
    readonly_user: str
    readonly_password: str
    statement_timeout_ms: int = DEFAULT_STATEMENT_TIMEOUT_MS


@dataclass(frozen=True)
class Settings:
    db: DatabaseConfig
    gemini_api_key: str | None
    gemini_model: str = DEFAULT_GEMINI_MODEL


def _env_or_default(key: str, default: str) -> str:
    value = os.environ.get(key)
    return value if value else default


def _build_dsn(user: str, password: str, host: str, port: str, db: str) -> str:
    return (
        f"postgresql://{quote_plus(user)}:{quote_plus(password)}"
        f"@{host}:{port}/{quote_plus(db)}"
    )


def load_settings() -> Settings:
    load_dotenv(override=False)

    host = _env_or_default("POSTGRES_HOST", "127.0.0.1")
    port = _env_or_default("POSTGRES_PORT", "5433")
    db_name = _env_or_default("POSTGRES_DB", "crowd_investing")

    admin_user = _env_or_default("POSTGRES_ADMIN_USER", "c360_admin")
    admin_password = _env_or_default("POSTGRES_ADMIN_PASSWORD", "c360_admin_pass")
    readonly_user = _env_or_default("POSTGRES_READONLY_USER", "c360_readonly")
    readonly_password = _env_or_default(
        "POSTGRES_READONLY_PASSWORD", "c360_readonly_pass"
    )

    admin_dsn = _env_or_default(
        "DATABASE_ADMIN_URL",
        _build_dsn(admin_user, admin_password, host, port, db_name),
    )
    readonly_dsn = _env_or_default(
        "DATABASE_READONLY_URL",
        _build_dsn(readonly_user, readonly_password, host, port, db_name),
    )

    timeout_ms = int(
        _env_or_default("STATEMENT_TIMEOUT_MS", str(DEFAULT_STATEMENT_TIMEOUT_MS))
    )
    api_key = os.environ.get("GEMINI_API_KEY") or None
    model = _env_or_default("GEMINI_MODEL", DEFAULT_GEMINI_MODEL)

    return Settings(
        db=DatabaseConfig(
            admin_dsn=admin_dsn,
            readonly_dsn=readonly_dsn,
            readonly_user=readonly_user,
            readonly_password=readonly_password,
            statement_timeout_ms=timeout_ms,
        ),
        gemini_api_key=api_key,
        gemini_model=model,
    )
