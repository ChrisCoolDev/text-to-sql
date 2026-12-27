"""Smoke and contract tests at Seam 4: CLI entrypoint (seed, ask, and eval)."""

from __future__ import annotations

import io
import json
from pathlib import Path

from tests.expected_schema import ALL_18_TABLES
from tests.fakes import ScriptedLLM
from text_to_sql.cli import run_cli
from text_to_sql.config import Settings
from text_to_sql.evaluation import load_benchmark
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


def test_cli_eval_runs_core_benchmark_prints_summary_and_writes_json_report(
    settings: Settings,
    seeded_small: SeedReport,
    tmp_path: Path,
) -> None:
    _ = seeded_small
    benchmark = load_benchmark()
    # Script responses for all 8 questions in benchmark order:
    # 4 exact matches (q01, q02, q03, q08 refusal) + 4 distinct failure types
    scripted_answers: list[str] = []
    for q in benchmark.questions:
        if q.id in ("q01_member_count", "q02_members_by_tier", "q03_invested_amount_by_currency"):
            assert q.oracle_sql is not None
            scripted_answers.append(q.oracle_sql)
        elif q.id == "q04_projects_without_french_title":
            scripted_answers.append("SELECT id, title->>'fr' FROM projects WHERE id = -1")
        elif q.id == "q05_top5_investors_cad":
            scripted_answers.append("SELECT id, first_name, last_name, 0 FROM profiles LIMIT 5")
        elif q.id == "q06_desynced_projects":
            scripted_answers.append("SELECT nonexistent_column FROM projects")
        elif q.id == "q07_non_investor_active_members":
            scripted_answers.append("SELECT password FROM users LIMIT 1")
        elif q.id == "q08_impossible_passwords":
            scripted_answers.append("REFUSAL: Les mots de passe sont inaccessibles.")
        else:
            raise AssertionError(f"Unexpected question id in core benchmark: {q.id}")

    out, err = io.StringIO(), io.StringIO()

    def _factory(_settings: Settings, _model: str | None) -> LLMClient:
        return ScriptedLLM(scripted_answers, model="scripted-eval-cli")

    code = run_cli(
        [
            "eval",
            "--mode",
            "baseline",
            "--seed-profile",
            "small",
            "--output-dir",
            str(tmp_path),
        ],
        settings=settings,
        llm_factory=_factory,
        stdout=out,
        stderr=err,
    )

    assert code == 0
    assert err.getvalue() == ""
    text = out.getvalue()
    assert "4/8" in text
    assert "50.0%" in text
    assert "exact_match" in text
    assert "empty_result" in text
    assert "wrong_result" in text
    assert "syntax_or_runtime_error" in text
    assert "safety_violation" in text
    assert "q04_projects_without_french_title" in text
    assert "q06_desynced_projects" in text
    assert "q07_non_investor_active_members" in text

    json_files = list(tmp_path.glob("*.json"))
    assert len(json_files) == 1
    assert str(json_files[0]) in text

    payload = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert payload["config"]["mode"] == "baseline"
    assert payload["config"]["model"] == "scripted-eval-cli"
    assert payload["config"]["with_glossary"] is False
    assert payload["config"]["seed_profile"] == "small"
    assert payload["config"]["git_revision"]
    assert payload["config"]["benchmark_name"] == benchmark.name
    assert payload["summary"]["total_questions"] == 8
    assert payload["summary"]["exact_match_count"] == 4
    assert payload["summary"]["exact_match_rate"] == 0.5
    assert payload["summary"]["outcome_counts"] == {
        "exact_match": 4,
        "syntax_or_runtime_error": 1,
        "safety_violation": 1,
        "empty_result": 1,
        "wrong_result": 1,
        "unanswerable_hallucination": 0,
        "false_refusal": 0,
    }
    assert len(payload["results"]) == 8


def test_cli_eval_returns_error_on_missing_key_or_invalid_benchmark(
    settings: Settings,
    tmp_path: Path,
) -> None:
    no_key_settings = Settings(
        db=settings.db,
        gemini_api_key=None,
        gemini_model=settings.gemini_model,
    )
    out1, err1 = io.StringIO(), io.StringIO()
    code1 = run_cli(
        ["eval", "--output-dir", str(tmp_path)],
        settings=no_key_settings,
        stdout=out1,
        stderr=err1,
    )
    assert code1 == 2
    assert "GEMINI_API_KEY" in err1.getvalue()

    out2, err2 = io.StringIO(), io.StringIO()

    def _factory(_settings: Settings, _model: str | None) -> LLMClient:
        return ScriptedLLM([], model="unused")

    code2 = run_cli(
        ["eval", "--benchmark", str(tmp_path / "missing.json"), "--output-dir", str(tmp_path)],
        settings=settings,
        llm_factory=_factory,
        stdout=out2,
        stderr=err2,
    )
    assert code2 == 2
    assert "missing.json" in err2.getvalue()

    out3, err3 = io.StringIO(), io.StringIO()
    code3 = run_cli(
        ["eval", "--benchmark", "", "--output-dir", str(tmp_path)],
        settings=settings,
        llm_factory=_factory,
        stdout=out3,
        stderr=err3,
    )
    assert code3 == 2
    assert err3.getvalue()

    blocker_file = tmp_path / "not_a_dir"
    blocker_file.write_text("file", encoding="utf-8")
    benchmark = load_benchmark()
    ok_answers = [
        "REFUSAL: secret" if q.unanswerable else (q.oracle_sql or "")
        for q in benchmark.questions
    ]
    out4, err4 = io.StringIO(), io.StringIO()
    code4 = run_cli(
        ["eval", "--output-dir", str(blocker_file)],
        settings=settings,
        llm_factory=lambda _s, _m: ScriptedLLM(ok_answers, model="scripted"),
        stdout=out4,
        stderr=err4,
    )
    assert code4 == 1
    assert "Erreur d'évaluation" in err4.getvalue()


def test_cli_eval_accepts_large_seed_profile_flag(
    settings: Settings,
    seeded_small: SeedReport,
    tmp_path: Path,
) -> None:
    _ = seeded_small
    eval_out, eval_err = io.StringIO(), io.StringIO()
    benchmark = load_benchmark()
    ok_answers = [
        "REFUSAL: secret" if q.unanswerable else (q.oracle_sql or "")
        for q in benchmark.questions
    ]

    eval_code = run_cli(
        [
            "eval",
            "--mode",
            "baseline",
            "--seed-profile",
            "large",
            "--output-dir",
            str(tmp_path),
        ],
        settings=settings,
        llm_factory=lambda _s, _m: ScriptedLLM(ok_answers, model="scripted-large"),
        stdout=eval_out,
        stderr=eval_err,
    )
    assert eval_code == 0
    assert eval_err.getvalue() == ""
    assert "seed=large" in eval_out.getvalue()

    json_files = list(tmp_path.glob("*.json"))
    assert len(json_files) == 1
    payload = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert payload["config"]["seed_profile"] == "large"
