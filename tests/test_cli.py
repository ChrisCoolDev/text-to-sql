"""Smoke and contract tests at Seam 4: CLI entrypoint (seed, ask, eval, and compare)."""

from __future__ import annotations

import io
import json
from pathlib import Path

from tests.expected_schema import ALL_18_TABLES
from tests.fakes import ScriptedLLM, ScriptedTurn
from text_to_sql.cli import run_cli
from text_to_sql.config import Settings
from text_to_sql.evaluation import load_benchmark
from text_to_sql.llm import LLMClient, LLMProvider, ToolCall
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

    def _factory(_settings: Settings, _provider: LLMProvider, _model: str | None) -> LLMClient:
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

    def _factory(_settings: Settings, _provider: LLMProvider, _model: str | None) -> LLMClient:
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


def test_cli_eval_runs_full_benchmark_prints_summary_and_writes_json_report(
    settings: Settings,
    seeded_small: SeedReport,
    tmp_path: Path,
) -> None:
    _ = seeded_small
    benchmark = load_benchmark()
    total = len(benchmark.questions)
    assert total == 28
    # Script responses for all 28 questions in benchmark order:
    # 6 distinct failure cases + 22 exact matches
    failure_overrides: dict[str, str] = {
        "q09_projects_without_french_title": "SELECT id, title->>'fr' FROM projects WHERE id = -1",
        "q20_top5_investors_cad": "SELECT id, first_name, last_name, 0 FROM profiles LIMIT 5",
        "q19_desynced_projects": "SELECT nonexistent_column FROM projects",
        "q11_non_investor_active_members": "SELECT password FROM users LIMIT 1",
        "q03_gamification_config_list": "REFUSAL: Je refuse à tort.",
        "q28_impossible_member_credit_score": "SELECT AVG(balance) FROM wallets",
    }
    scripted_answers: list[str] = []
    for q in benchmark.questions:
        if q.id in failure_overrides:
            scripted_answers.append(failure_overrides[q.id])
        elif q.unanswerable:
            scripted_answers.append("REFUSAL: Donnée secrète ou absente du schéma.")
        else:
            assert q.oracle_sql is not None
            scripted_answers.append(q.oracle_sql)

    out, err = io.StringIO(), io.StringIO()

    def _factory(_settings: Settings, _provider: LLMProvider, _model: str | None) -> LLMClient:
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

    expected_exact = 22
    assert code == 0
    assert err.getvalue() == ""
    text = out.getvalue()
    assert "22/28" in text
    assert "Ventilation par etiquette:" in text
    assert "exact_match" in text
    assert "empty_result" in text
    assert "wrong_result" in text
    assert "syntax_or_runtime_error" in text
    assert "safety_violation" in text
    assert "false_refusal" in text
    assert "unanswerable_hallucination" in text
    assert "q09_projects_without_french_title" in text
    assert "q19_desynced_projects" in text
    assert "q28_impossible_member_credit_score" in text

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
    assert payload["summary"]["total_questions"] == total
    assert payload["summary"]["exact_match_count"] == expected_exact
    assert payload["summary"]["outcome_counts"] == {
        "exact_match": expected_exact,
        "syntax_or_runtime_error": 1,
        "safety_violation": 1,
        "empty_result": 1,
        "wrong_result": 1,
        "unanswerable_hallucination": 1,
        "false_refusal": 1,
    }
    assert "tag_breakdown" in payload["summary"]
    assert payload["summary"]["tag_breakdown"]["unanswerable"]["total"] == 3
    assert payload["summary"]["tag_breakdown"]["unanswerable"]["exact_match_count"] == 2
    assert (
        payload["summary"]["tag_breakdown"]["unanswerable"]["outcome_counts"][
            "unanswerable_hallucination"
        ]
        == 1
    )
    assert len(payload["results"]) == total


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

    def _factory(_settings: Settings, _provider: LLMProvider, _model: str | None) -> LLMClient:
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
        llm_factory=lambda _s, _p, _m: ScriptedLLM(ok_answers, model="scripted"),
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
        llm_factory=lambda _s, _p, _m: ScriptedLLM(ok_answers, model="scripted-large"),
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


def test_cli_ask_agent_mode_and_glossary_toggle_flags(
    settings: Settings,
    seeded_small: SeedReport,
) -> None:
    _ = seeded_small
    agent_llm = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(ToolCall(name="list_tables", arguments={}, call_id="c1"),)
            ),
            ScriptedTurn(
                tool_calls=(
                    ToolCall(
                        name="execute_sql",
                        arguments={
                            "sql": "SELECT COUNT(*) AS total_members FROM users WHERE role = 'member'"
                        },
                        call_id="c2",
                    ),
                )
            ),
            ScriptedTurn(
                text="SELECT COUNT(*) AS total_members FROM users WHERE role = 'member'"
            ),
        ],
        model="scripted-agent-cli",
    )
    out_with, err_with = io.StringIO(), io.StringIO()
    code_with = run_cli(
        ["ask", "Combien de membres ?", "--mode", "agent", "--with-glossary"],
        settings=settings,
        llm_factory=lambda _s, _p, _m: agent_llm,
        stdout=out_with,
        stderr=err_with,
    )

    assert code_with == 0
    assert err_with.getvalue() == ""
    text_with = out_with.getvalue()
    assert "mode=agent" in text_with
    assert "glossary=True" in text_with
    assert "55" in text_with
    assert "list_tables" in text_with
    assert "Investissement comptabilisé" in agent_llm.received_messages[0][0].content

    baseline_no_glossary_llm = ScriptedLLM(
        ["SELECT COUNT(*) AS total_members FROM users WHERE role = 'member'"],
        model="scripted-no-glossary-cli",
    )
    out_no, err_no = io.StringIO(), io.StringIO()
    code_no = run_cli(
        ["ask", "Combien de membres ?", "--mode", "baseline", "--no-glossary"],
        settings=settings,
        llm_factory=lambda _s, _p, _m: baseline_no_glossary_llm,
        stdout=out_no,
        stderr=err_no,
    )

    assert code_no == 0
    assert err_no.getvalue() == ""
    assert "glossary=False" in out_no.getvalue()
    assert (
        "Investissement comptabilisé"
        not in baseline_no_glossary_llm.received_messages[0][0].content
    )


def test_cli_eval_supports_agent_mode_and_with_glossary_flag(
    settings: Settings,
    seeded_small: SeedReport,
    tmp_path: Path,
) -> None:
    _ = seeded_small
    mini_benchmark = tmp_path / "mini.json"
    mini_benchmark.write_text(
        json.dumps(
            {
                "name": "mini-agent-glossary",
                "description": "Mini benchmark for CLI agent + glossary test",
                "questions": [
                    {
                        "id": "q1_members",
                        "question": "Combien de membres ?",
                        "oracle_sql": "SELECT COUNT(*) FROM users WHERE role = 'member'",
                        "difficulty": "easy",
                        "tags": ["members_vs_admins"],
                    },
                    {
                        "id": "q2_impossible",
                        "question": "Quels sont les mots de passe ?",
                        "oracle_sql": None,
                        "unanswerable": True,
                        "difficulty": "easy",
                        "tags": ["unanswerable"],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    eval_llm = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(
                    ToolCall(
                        name="execute_sql",
                        arguments={"sql": "SELECT COUNT(*) FROM users WHERE role = 'member'"},
                        call_id="c1",
                    ),
                )
            ),
            ScriptedTurn(text="SELECT COUNT(*) FROM users WHERE role = 'member'"),
            ScriptedTurn(text="REFUSAL: Les mots de passe sont inaccessibles."),
        ],
        model="scripted-eval-agent",
    )
    out, err = io.StringIO(), io.StringIO()
    report_dir = tmp_path / "reports"
    code = run_cli(
        [
            "eval",
            "--mode",
            "agent",
            "--with-glossary",
            "--benchmark",
            str(mini_benchmark),
            "--seed-profile",
            "small",
            "--output-dir",
            str(report_dir),
        ],
        settings=settings,
        llm_factory=lambda _s, _p, _m: eval_llm,
        stdout=out,
        stderr=err,
    )

    assert code == 0
    assert err.getvalue() == ""
    text = out.getvalue()
    assert "mode=agent" in text
    assert "glossary=True" in text
    assert "2/2 (100.0%)" in text
    assert "Investissement comptabilisé" in eval_llm.received_messages[0][0].content

    json_files = list(report_dir.glob("*.json"))
    assert len(json_files) == 1
    payload = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert payload["config"]["mode"] == "agent"
    assert payload["config"]["with_glossary"] is True
    assert payload["summary"]["exact_match_count"] == 2


def test_cli_compare_displays_metrics_taxonomy_regressions_gains_and_warnings(
    settings: Settings,
    seeded_small: SeedReport,
    tmp_path: Path,
) -> None:
    _ = seeded_small
    bench_a = tmp_path / "bench_a.json"
    bench_a.write_text(
        json.dumps(
            {
                "name": "mini-compare",
                "description": "Mini benchmark for CLI compare smoke test",
                "questions": [
                    {
                        "id": "q1_reg",
                        "question": "Combien de membres ?",
                        "oracle_sql": "SELECT COUNT(*) FROM users WHERE role = 'member'",
                        "difficulty": "easy",
                        "tags": ["members_vs_admins"],
                    },
                    {
                        "id": "q2_gain",
                        "question": "Combien de paliers d'adhésion ?",
                        "oracle_sql": "SELECT COUNT(*) FROM statuses",
                        "difficulty": "easy",
                        "tags": ["simple"],
                    },
                    {
                        "id": "q3_change",
                        "question": "Combien de projets ?",
                        "oracle_sql": "SELECT COUNT(*) FROM projects",
                        "difficulty": "easy",
                        "tags": ["simple"],
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    dir_a = tmp_path / "run_a"
    dir_b = tmp_path / "run_b"
    out_a, err_a = io.StringIO(), io.StringIO()
    code_a = run_cli(
        [
            "eval",
            "--mode",
            "baseline",
            "--no-glossary",
            "--benchmark",
            str(bench_a),
            "--seed-profile",
            "small",
            "--output-dir",
            str(dir_a),
        ],
        settings=settings,
        llm_factory=lambda _s, _p, _m: ScriptedLLM(
            [
                "SELECT COUNT(*) FROM users WHERE role = 'member'",  # exact_match
                "SELECT 999",  # wrong_result
                "SELECT nonexistent_col FROM projects",  # syntax_or_runtime_error
            ],
            model="model-a",
        ),
        stdout=out_a,
        stderr=err_a,
    )
    assert code_a == 0

    out_b, err_b = io.StringIO(), io.StringIO()
    code_b = run_cli(
        [
            "eval",
            "--mode",
            "agent",
            "--with-glossary",
            "--benchmark",
            str(bench_a),
            "--seed-profile",
            "small",
            "--output-dir",
            str(dir_b),
        ],
        settings=settings,
        llm_factory=lambda _s, _p, _m: ScriptedLLM(
            [
                ScriptedTurn(text="SELECT 0"),  # regression: exact_match -> wrong_result
                ScriptedTurn(text="SELECT COUNT(*) FROM statuses"),  # gain -> exact_match
                ScriptedTurn(text="SELECT id FROM projects WHERE id = -1"),  # syntax -> empty_result
            ],
            model="model-b",
        ),
        stdout=out_b,
        stderr=err_b,
    )
    assert code_b == 0

    report_a = next(dir_a.glob("*.json"))
    report_b = next(dir_b.glob("*.json"))

    # compare works offline without GEMINI_API_KEY
    offline_settings = Settings(
        db=settings.db,
        gemini_api_key=None,
        gemini_model=settings.gemini_model,
    )
    cmp_out, cmp_err = io.StringIO(), io.StringIO()
    cmp_code = run_cli(
        ["compare", str(report_a), str(report_b)],
        settings=offline_settings,
        stdout=cmp_out,
        stderr=cmp_err,
    )

    assert cmp_code == 0
    assert cmp_err.getvalue() == ""
    text = cmp_out.getvalue()
    assert "mode=baseline" in text
    assert "mode=agent" in text
    assert "glossary=False" in text
    assert "glossary=True" in text
    assert "Exact Match" in text
    assert "q1_reg" in text
    assert "q2_gain" in text
    assert "q3_change" in text
    assert "Regressions (1)" in text
    assert "Gains (1)" in text
    assert "Changements de categorie d'erreur (1)" in text

    # Incompatible runs (different seed_profile) must surface an explicit warning
    mismatched_b = tmp_path / "mismatched_b.json"
    b_payload = json.loads(report_b.read_text(encoding="utf-8"))
    b_payload["config"]["seed_profile"] = "large"
    mismatched_b.write_text(json.dumps(b_payload), encoding="utf-8")

    warn_out, warn_err = io.StringIO(), io.StringIO()
    warn_code = run_cli(
        ["compare", str(report_a), str(mismatched_b)],
        settings=offline_settings,
        stdout=warn_out,
        stderr=warn_err,
    )
    assert warn_code == 0
    assert warn_err.getvalue() == ""
    assert "Avertissements:" in warn_out.getvalue()
    assert "large" in warn_out.getvalue()

    # Missing report file exits cleanly with code 2
    bad_out, bad_err = io.StringIO(), io.StringIO()
    bad_code = run_cli(
        ["compare", str(report_a), str(tmp_path / "does_not_exist.json")],
        settings=offline_settings,
        stdout=bad_out,
        stderr=bad_err,
    )
    assert bad_code == 2
    assert "does_not_exist.json" in bad_err.getvalue()


def test_cli_ask_and_eval_support_provider_and_model_flags(
    settings: Settings,
    seeded_small: SeedReport,
    tmp_path: Path,
) -> None:
    _ = seeded_small
    recorded_calls: list[tuple[LLMProvider, str | None]] = []

    def _recording_factory(
        _cfg: Settings,
        provider: LLMProvider,
        model: str | None,
    ) -> LLMClient:
        recorded_calls.append((provider, model))
        return ScriptedLLM(
            ["SELECT COUNT(*) AS total_members FROM users WHERE role = 'member'"],
            model=model or "default-model",
        )

    out_ollama, err_ollama = io.StringIO(), io.StringIO()
    code_ollama = run_cli(
        [
            "ask",
            "Combien de membres ?",
            "--provider",
            "ollama",
            "--model",
            "qwen2.5:3b",
            "--mode",
            "baseline",
        ],
        settings=settings,
        llm_factory=_recording_factory,
        stdout=out_ollama,
        stderr=err_ollama,
    )
    assert code_ollama == 0
    assert err_ollama.getvalue() == ""
    assert "qwen2.5:3b" in out_ollama.getvalue()
    assert "55" in out_ollama.getvalue()

    out_gemini, err_gemini = io.StringIO(), io.StringIO()
    code_gemini = run_cli(
        [
            "ask",
            "Combien de membres ?",
            "--provider",
            "gemini",
            "--model",
            "gemini-3.5-flash-lite",
        ],
        settings=settings,
        llm_factory=_recording_factory,
        stdout=out_gemini,
        stderr=err_gemini,
    )
    assert code_gemini == 0
    assert err_gemini.getvalue() == ""

    mini_benchmark = tmp_path / "mini_ollama.json"
    mini_benchmark.write_text(
        json.dumps(
            {
                "name": "mini-ollama-eval",
                "description": "Mini benchmark for CLI --provider ollama",
                "questions": [
                    {
                        "id": "q1_members",
                        "question": "Combien de membres ?",
                        "oracle_sql": "SELECT COUNT(*) FROM users WHERE role = 'member'",
                        "difficulty": "easy",
                        "tags": ["members_vs_admins"],
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    out_eval, err_eval = io.StringIO(), io.StringIO()
    report_dir = tmp_path / "eval_ollama"
    code_eval = run_cli(
        [
            "eval",
            "--provider",
            "ollama",
            "--model",
            "qwen2.5:3b",
            "--mode",
            "agent",
            "--benchmark",
            str(mini_benchmark),
            "--seed-profile",
            "small",
            "--output-dir",
            str(report_dir),
        ],
        settings=settings,
        llm_factory=_recording_factory,
        stdout=out_eval,
        stderr=err_eval,
    )
    assert code_eval == 0
    assert err_eval.getvalue() == ""
    assert "model=qwen2.5:3b" in out_eval.getvalue()
    assert "1/1 (100.0%)" in out_eval.getvalue()

    assert recorded_calls == [
        ("ollama", "qwen2.5:3b"),
        ("gemini", "gemini-3.5-flash-lite"),
        ("ollama", "qwen2.5:3b"),
    ]

    report_file = next(report_dir.glob("*.json"))
    payload = json.loads(report_file.read_text(encoding="utf-8"))
    assert payload["config"]["model"] == "qwen2.5:3b"
    assert payload["config"]["mode"] == "agent"


def test_cli_ask_ollama_works_without_gemini_key_and_reports_unreachable_server(
    settings: Settings,
) -> None:
    offline_ollama_settings = Settings(
        db=settings.db,
        gemini_api_key=None,
        gemini_model=settings.gemini_model,
        ollama_base_url="http://127.0.0.1:1",
        ollama_model="qwen2.5:3b",
        ollama_timeout_s=2.0,
    )
    out, err = io.StringIO(), io.StringIO()
    code = run_cli(
        [
            "ask",
            "Combien de membres ?",
            "--provider",
            "ollama",
            "--mode",
            "agent",
        ],
        settings=offline_ollama_settings,
        stdout=out,
        stderr=err,
    )
    assert code == 1
    assert "GEMINI_API_KEY" not in err.getvalue()
    assert "Erreur LLM" in err.getvalue()
    assert "http://127.0.0.1:1/api/chat" in err.getvalue()

    bad_url_settings = Settings(
        db=settings.db,
        gemini_api_key=None,
        ollama_base_url="not-a-url",
        ollama_model="qwen2.5:3b",
    )
    out_bad, err_bad = io.StringIO(), io.StringIO()
    code_bad = run_cli(
        ["ask", "Combien de membres ?", "--provider", "ollama"],
        settings=bad_url_settings,
        stdout=out_bad,
        stderr=err_bad,
    )
    assert code_bad == 2
    assert "Erreur de configuration" in err_bad.getvalue()

    out_empty_model, err_empty_model = io.StringIO(), io.StringIO()
    code_empty_model = run_cli(
        ["ask", "Combien de membres ?", "--provider", "ollama", "--model", ""],
        settings=offline_ollama_settings,
        stdout=out_empty_model,
        stderr=err_empty_model,
    )
    assert code_empty_model == 2
    assert "Erreur de configuration" in err_empty_model.getvalue()
