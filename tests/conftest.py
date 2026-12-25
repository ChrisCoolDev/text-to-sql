"""Shared pytest fixtures for PostgreSQL Docker integration tests."""

from __future__ import annotations

import pytest

from text_to_sql.config import Settings, load_settings
from text_to_sql.db import DatabaseExecutor
from text_to_sql.seed import SeedReport, seed_database


@pytest.fixture(scope="session")
def settings() -> Settings:
    return load_settings()


@pytest.fixture(scope="session")
def seeded_small(settings: Settings) -> SeedReport:
    return seed_database(db=settings.db, profile="small")


@pytest.fixture(scope="session")
def executor(settings: Settings, seeded_small: SeedReport) -> DatabaseExecutor:
    _ = seeded_small
    return DatabaseExecutor(
        readonly_dsn=settings.db.readonly_dsn,
        statement_timeout_ms=settings.db.statement_timeout_ms,
    )
