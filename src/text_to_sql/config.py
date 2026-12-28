"""Application configuration loaded from environment variables and optional .env."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

from dotenv import load_dotenv

DEFAULT_STATEMENT_TIMEOUT_MS = 5000
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_OLLAMA_BASE_URL = "http://localhost:11434"
DEFAULT_OLLAMA_MODEL = "qwen2.5:3b"
DEFAULT_OLLAMA_TIMEOUT_S = 120.0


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
    ollama_base_url: str = DEFAULT_OLLAMA_BASE_URL
    ollama_model: str = DEFAULT_OLLAMA_MODEL
    ollama_timeout_s: float = DEFAULT_OLLAMA_TIMEOUT_S


def _env_or_default(key: str, default: str) -> str:
    value = os.environ.get(key)
    return value if value else default


def _build_dsn(user: str, password: str, host: str, port: str, db: str) -> str:
    return (
        f"postgresql://{quote_plus(user)}:{quote_plus(password)}"
        f"@{host}:{port}/{quote_plus(db)}"
    )


def load_settings(dotenv_path: Path | None = None) -> Settings:
    load_dotenv(dotenv_path=dotenv_path, override=False)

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
    ollama_base_url = _env_or_default("OLLAMA_BASE_URL", DEFAULT_OLLAMA_BASE_URL)
    ollama_model = _env_or_default("OLLAMA_MODEL", DEFAULT_OLLAMA_MODEL)
    ollama_timeout_s = float(
        _env_or_default("OLLAMA_TIMEOUT_S", str(DEFAULT_OLLAMA_TIMEOUT_S))
    )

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
        ollama_base_url=ollama_base_url,
        ollama_model=ollama_model,
        ollama_timeout_s=ollama_timeout_s,
    )
