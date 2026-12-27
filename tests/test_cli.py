"""Smoke and contract tests at Seam 4: CLI entrypoint (seed and ask)."""

from __future__ import annotations

import io

from tests.expected_schema import ALL_18_TABLES
from tests.fakes import ScriptedLLM
from text_to_sql.cli import run_cli
from text_to_sql.config import Settings
from text_to_sql.llm import LLMClient
from text_to_sql.seed import SeedReport


def test_cli_seed_small_is_repeatable_and_prints_counts_and_fingerprints(
    settings: Settings,
) -> None:
    out1, err1 = io.StringIO(), io.StringIO()
    out2, err2 = io.StringIO(), io.StringIO()

    code1 = run_cli(
        ["seed", "--profile", "small"], settings=settings, stdout=out1, stderr=err1
    )
    code2 = run_cli(
        ["seed", "--profile", "small"], settings=settings, stdout=out2, stderr=err2
    )

    assert code1 == 0
    assert code2 == 0
    assert err1.getvalue() == ""
    assert err2.getvalue() == ""
    assert out1.getvalue() == out2.getvalue()
    for table in sorted(ALL_18_TABLES):
        assert table in out1.getvalue()


def test_cli_ask_baseline_displays_sql_table_and_trace(
    settings: Settings,
    seeded_small: SeedReport,
) -> None:
    _ = seeded_small
    out, err = io.StringIO(), io.StringIO()

    def _factory(_settings: Settings, _model: str | None) -> LLMClient:
        return ScriptedLLM(
            ["SELECT COUNT(*) AS total_members FROM users WHERE role = 'member'"],
            model="scripted-cli",
        )

    code = run_cli(
        ["ask", "Combien de membres ?", "--mode", "baseline"],
        settings=settings,
        llm_factory=_factory,
        stdout=out,
        stderr=err,
    )

    assert code == 0
    assert err.getvalue() == ""
    text = out.getvalue()
    assert "SELECT COUNT(*) AS total_members FROM users WHERE role = 'member'" in text
    assert "total_members" in text
    assert "55" in text
    assert "scripted-cli" in text


def test_cli_ask_returns_nonzero_on_safety_violation(
    settings: Settings,
    seeded_small: SeedReport,
) -> None:
    _ = seeded_small
    out, err = io.StringIO(), io.StringIO()

    def _factory(_settings: Settings, _model: str | None) -> LLMClient:
        return ScriptedLLM(["SELECT password FROM users LIMIT 1"], model="scripted-cli")

    code = run_cli(
        ["ask", "Donne les mots de passe", "--mode", "baseline"],
        settings=settings,
        llm_factory=_factory,
        stdout=out,
        stderr=err,
    )

    assert code == 1
    assert "safety_violation" in err.getvalue()


def test_cli_ask_returns_clear_error_when_gemini_key_missing(
    settings: Settings,
) -> None:
    no_key_settings = Settings(
        db=settings.db,
        gemini_api_key=None,
        gemini_model=settings.gemini_model,
    )
    out, err = io.StringIO(), io.StringIO()

    code = run_cli(
        ["ask", "Combien de membres ?", "--mode", "baseline"],
        settings=no_key_settings,
        stdout=out,
        stderr=err,
    )

    assert code == 2
    assert "GEMINI_API_KEY" in err.getvalue()
