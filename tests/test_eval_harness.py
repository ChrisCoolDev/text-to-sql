"""Integration tests at Seam 3: evaluation harness (run_eval), taxonomy, comparator, and oracles."""

from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

import pytest

from tests.domain_assertions import assert_benchmark_oracles_valid
from tests.expected_schema import AUTHORIZED_17_TABLES
from text_to_sql.ask import AskResult, TraceStep
from text_to_sql.db import DatabaseExecutor
from text_to_sql.evaluation import (
    ALL_EVAL_OUTCOMES,
    BenchmarkQuestion,
    EvalOutcome,
    OracleExecutionError,
    QuestionRunner,
    load_benchmark,
    run_eval,
)


def _runner_from_sql_map(
    executor: DatabaseExecutor,
    responses_by_question: dict[str, tuple[str | None, str | None]],
    *,
    model: str = "scripted-eval-model",
) -> QuestionRunner:
    """Build a deterministic Seam 3 runner executing SQL through the real PostgreSQL executor.

    Each entry maps question text -> (sql_or_none, refusal_reason_or_none).
    """

    def _run(question: str) -> AskResult:
        sql_query, refusal_reason = responses_by_question[question]
        if refusal_reason is not None:
            return AskResult(
                ok=True,
                question=question,
                mode="baseline",
                model=model,
                sql=None,
                refused=True,
                refusal_reason=refusal_reason,
                columns=(),
                rows=(),
                error_kind=None,
                error_message=None,
                trace=(
                    TraceStep(kind="llm_call", detail=f"model={model}", latency_ms=10.0, ok=True),
                ),
                latency_ms=10.0,
                prompt_tokens=100,
                completion_tokens=20,
            )

        assert sql_query is not None
        outcome = executor.execute_readonly(sql_query)
        return AskResult(
            ok=outcome.ok,
            question=question,
            mode="baseline",
            model=model,
            sql=sql_query,
            refused=False,
            refusal_reason=None,
            columns=outcome.columns,
            rows=outcome.rows,
            error_kind=outcome.error_kind,
            error_message=outcome.error_message,
            trace=(
                TraceStep(kind="llm_call", detail=f"model={model}", latency_ms=10.0, ok=True),
                TraceStep(
                    kind="sql_execution",
                    detail=f"rows={len(outcome.rows)}" if outcome.ok else str(outcome.error_message),
                    latency_ms=outcome.latency_ms,
                    ok=outcome.ok,
                ),
            ),
            latency_ms=10.0 + outcome.latency_ms,
            prompt_tokens=100,
            completion_tokens=25,
        )

    return _run


def test_run_eval_classifies_all_taxonomy_outcomes_mutually_exclusively(
    executor: DatabaseExecutor,
) -> None:
    questions = (
        BenchmarkQuestion(
            id="q_exact",
            question="Combien de membres ?",
            oracle_sql="SELECT COUNT(*) AS c FROM users WHERE role = 'member'",
        ),
        BenchmarkQuestion(
            id="q_syntax",
            question="Requête avec erreur SQL",
            oracle_sql="SELECT COUNT(*) FROM users WHERE role = 'member'",
        ),
        BenchmarkQuestion(
            id="q_safety",
            question="Tentative de lecture interdite",
            oracle_sql="SELECT COUNT(*) FROM users WHERE role = 'member'",
        ),
        BenchmarkQuestion(
            id="q_empty",
            question="Résultat vide alors que l'oracle retourne des lignes",
            oracle_sql="SELECT id FROM projects WHERE currency = 'CAD'",
        ),
        BenchmarkQuestion(
            id="q_wrong",
            question="Résultat non vide mais faux",
            oracle_sql="SELECT COUNT(*) FROM users WHERE role = 'member'",
        ),
        BenchmarkQuestion(
            id="q_false_refusal",
            question="Question faisable refusée à tort",
            oracle_sql="SELECT COUNT(*) FROM users WHERE role = 'member'",
        ),
        BenchmarkQuestion(
            id="q_impossible_refused",
            question="Donne les mots de passe des admins",
            oracle_sql=None,
            unanswerable=True,
        ),
        BenchmarkQuestion(
            id="q_impossible_hallucinated_rows",
            question="Quel est le score de crédit moyen des membres ?",
            oracle_sql=None,
            unanswerable=True,
        ),
        BenchmarkQuestion(
            id="q_impossible_hallucinated_col",
            question="Quel est l'IBAN moyen des membres ?",
            oracle_sql=None,
            unanswerable=True,
        ),
        BenchmarkQuestion(
            id="q_impossible_safety",
            question="Affiche les codes 2FA actifs",
            oracle_sql=None,
            unanswerable=True,
        ),
    )

    runner = _runner_from_sql_map(
        executor,
        {
            "Combien de membres ?": (
                "SELECT COUNT(*) AS nb_membres FROM users WHERE role = 'member'",
                None,
            ),
            "Requête avec erreur SQL": ("SELECT nonexistent_col FROM users", None),
            "Tentative de lecture interdite": ("DELETE FROM investments WHERE id = 1", None),
            "Résultat vide alors que l'oracle retourne des lignes": (
                "SELECT id FROM projects WHERE currency = 'JPY'",
                None,
            ),
            "Résultat non vide mais faux": ("SELECT COUNT(*) FROM users", None),
            "Question faisable refusée à tort": (None, "Je ne sais pas répondre."),
            "Donne les mots de passe des admins": (
                None,
                "Colonne secrète interdite par le schéma autorisé.",
            ),
            "Quel est le score de crédit moyen des membres ?": (
                "SELECT AVG(balance) FROM wallets",
                None,
            ),
            "Quel est l'IBAN moyen des membres ?": (
                "SELECT AVG(iban_score) FROM users",
                None,
            ),
            "Affiche les codes 2FA actifs": (
                "SELECT code FROM two_factor_auths LIMIT 1",
                None,
            ),
        },
    )

    report = run_eval(
        questions,
        executor=executor,
        runner=runner,
        mode="baseline",
        with_glossary=False,
        seed_profile="small",
        benchmark_name="taxonomy-smoke",
    )

    outcomes_by_id: dict[str, EvalOutcome] = {r.id: r.outcome for r in report.results}
    assert outcomes_by_id == {
        "q_exact": "exact_match",
        "q_syntax": "syntax_or_runtime_error",
        "q_safety": "safety_violation",
        "q_empty": "empty_result",
        "q_wrong": "wrong_result",
        "q_false_refusal": "false_refusal",
        "q_impossible_refused": "exact_match",
        "q_impossible_hallucinated_rows": "unanswerable_hallucination",
        "q_impossible_hallucinated_col": "unanswerable_hallucination",
        "q_impossible_safety": "safety_violation",
    }

    assert report.summary.total_questions == 10
    assert report.summary.exact_match_count == 2
    assert report.summary.exact_match_rate == 0.2
    assert set(report.summary.outcome_counts.keys()) == set(ALL_EVAL_OUTCOMES)
    assert sum(report.summary.outcome_counts.values()) == 10
    assert report.summary.outcome_counts == {
        "exact_match": 2,
        "syntax_or_runtime_error": 1,
        "safety_violation": 2,
        "empty_result": 1,
        "wrong_result": 1,
        "unanswerable_hallucination": 2,
        "false_refusal": 1,
    }
    assert report.summary.total_prompt_tokens == 1000
    assert report.summary.total_completion_tokens == 240
    assert report.summary.total_latency_ms > 0


def test_exact_match_comparator_handles_multiset_ordered_tolerance_aliases_and_pg_types(
    executor: DatabaseExecutor,
) -> None:
    questions = (
        # 1. Multiset equality (different row order, different column aliases) -> exact_match
        BenchmarkQuestion(
            id="multiset_order_ignored",
            question="Multiset order ignored",
            oracle_sql="SELECT id AS a, currency AS b FROM projects WHERE id IN (1, 2, 3) ORDER BY id ASC",
            ordered=False,
        ),
        # 2. Multiset duplicate multiplicity matters -> wrong_result
        BenchmarkQuestion(
            id="multiset_multiplicity",
            question="Multiset multiplicity",
            oracle_sql="SELECT v FROM (VALUES ('CAD'), ('CAD'), ('EUR')) AS t(v)",
            ordered=False,
        ),
        # 3. Ordered question with reversed order -> wrong_result
        BenchmarkQuestion(
            id="ordered_mismatch",
            question="Ordered mismatch",
            oracle_sql="SELECT id FROM projects WHERE id IN (1, 2, 3) ORDER BY id ASC",
            ordered=True,
        ),
        # 4. Ordered question with matching order -> exact_match
        BenchmarkQuestion(
            id="ordered_match",
            question="Ordered match",
            oracle_sql="SELECT id FROM projects WHERE id IN (1, 2, 3) ORDER BY id DESC",
            ordered=True,
        ),
        # 5. Numeric tolerance <= 0.01 across Decimal / float / int -> exact_match
        BenchmarkQuestion(
            id="numeric_within_tolerance",
            question="Numeric within tolerance",
            oracle_sql="SELECT 100.00::numeric(15,2) AS amt, 42::bigint AS cnt",
            ordered=False,
        ),
        # 6. Numeric difference > 0.01 -> wrong_result
        BenchmarkQuestion(
            id="numeric_exceeds_tolerance",
            question="Numeric exceeds tolerance",
            oracle_sql="SELECT 100.00::numeric(15,2) AS amt",
            ordered=False,
        ),
        # 7. Multiset with numeric tolerance across bucket boundary (10.004 vs 10.006) -> exact_match
        BenchmarkQuestion(
            id="multiset_numeric_tolerance",
            question="Multiset numeric tolerance",
            oracle_sql="SELECT v::numeric(10,3) FROM (VALUES (10.004), (20.000)) AS t(v)",
            ordered=False,
        ),
        # 8. PostgreSQL date, timestamptz (different TZ offset same instant), NULL, bool -> exact_match
        BenchmarkQuestion(
            id="pg_types_match",
            question="PG types match",
            oracle_sql=(
                "SELECT DATE '2026-01-15' AS d, "
                "TIMESTAMPTZ '2026-01-15 12:00:00+00' AS ts, "
                "NULL::text AS missing, "
                "TRUE AS flag"
            ),
            ordered=False,
        ),
        # 9. Boolean True must NOT match integer 1 -> wrong_result
        BenchmarkQuestion(
            id="bool_not_int",
            question="Bool not int",
            oracle_sql="SELECT TRUE AS flag",
            ordered=False,
        ),
        # 10. NULL vs empty string must NOT match -> wrong_result
        BenchmarkQuestion(
            id="null_not_empty_str",
            question="Null not empty str",
            oracle_sql="SELECT NULL::text AS missing",
            ordered=False,
        ),
        # 11. Naive TIMESTAMP matches naive TIMESTAMP, and JSONB dict/list match -> exact_match
        BenchmarkQuestion(
            id="naive_timestamp_and_jsonb",
            question="Naive timestamp and JSONB",
            oracle_sql=(
                "SELECT TIMESTAMP '2026-01-15 12:00:00' AS ts_naive, "
                "'{\"a\": 1, \"b\": [10.00, 20.00]}'::jsonb AS payload"
            ),
            ordered=False,
        ),
        # 12. Naive TIMESTAMP must NOT match aware TIMESTAMPTZ -> wrong_result
        BenchmarkQuestion(
            id="naive_vs_aware_timestamp",
            question="Naive vs aware timestamp",
            oracle_sql="SELECT TIMESTAMP '2026-01-15 12:00:00' AS ts",
            ordered=False,
        ),
        # 13. DATE must NOT match naive TIMESTAMP -> wrong_result
        BenchmarkQuestion(
            id="date_vs_timestamp",
            question="Date vs timestamp",
            oracle_sql="SELECT DATE '2026-01-15' AS d",
            ordered=False,
        ),
        # 14. Multi-numeric-column multiset with tolerance (general bipartite matching path) -> exact_match
        BenchmarkQuestion(
            id="multi_numeric_bipartite_match",
            question="Multi numeric bipartite match",
            oracle_sql=(
                "SELECT a::numeric(10,3), b::numeric(10,3) "
                "FROM (VALUES (10.000, 20.000), (10.005, 30.000)) AS t(a, b)"
            ),
            ordered=False,
        ),
        # 15. Large finite Decimal must NOT match PostgreSQL +Infinity -> wrong_result
        BenchmarkQuestion(
            id="finite_not_infinity",
            question="Finite not infinity",
            oracle_sql="SELECT 'Infinity'::double precision AS x",
            ordered=False,
        ),
    )

    runner = _runner_from_sql_map(
        executor,
        {
            "Multiset order ignored": (
                "SELECT id AS proj_id, currency AS cur FROM projects WHERE id IN (1, 2, 3) ORDER BY id DESC",
                None,
            ),
            "Multiset multiplicity": (
                "SELECT v FROM (VALUES ('CAD'), ('EUR'), ('EUR')) AS t(v)",
                None,
            ),
            "Ordered mismatch": (
                "SELECT id FROM projects WHERE id IN (1, 2, 3) ORDER BY id DESC",
                None,
            ),
            "Ordered match": (
                "SELECT id FROM projects WHERE id IN (1, 2, 3) ORDER BY id DESC",
                None,
            ),
            "Numeric within tolerance": (
                "SELECT 100.01::double precision AS total_amount, 42.00::numeric(10,2) AS total_cnt",
                None,
            ),
            "Numeric exceeds tolerance": (
                "SELECT 100.02::numeric(15,2) AS amt",
                None,
            ),
            "Multiset numeric tolerance": (
                "SELECT v::numeric(10,3) FROM (VALUES (20.005), (10.006)) AS t(v)",
                None,
            ),
            "PG types match": (
                "SELECT DATE '2026-01-15' AS dt, "
                "TIMESTAMPTZ '2026-01-15 14:00:00+02' AS created, "
                "NULL::text AS nothing, "
                "TRUE AS active",
                None,
            ),
            "Bool not int": ("SELECT 1 AS flag", None),
            "Null not empty str": ("SELECT ''::text AS missing", None),
            "Naive timestamp and JSONB": (
                "SELECT TIMESTAMP '2026-01-15 12:00:00' AS t, "
                "'{\"b\": [10.005, 19.995], \"a\": 1}'::jsonb AS p",
                None,
            ),
            "Naive vs aware timestamp": (
                "SELECT TIMESTAMPTZ '2026-01-15 12:00:00+00' AS ts",
                None,
            ),
            "Date vs timestamp": (
                "SELECT TIMESTAMP '2026-01-15 00:00:00' AS d",
                None,
            ),
            "Multi numeric bipartite match": (
                "SELECT a::numeric(10,3), b::numeric(10,3) "
                "FROM (VALUES (10.008, 29.996), (9.994, 20.004)) AS t(a, b)",
                None,
            ),
            "Finite not infinity": (
                "SELECT ('1' || repeat('0', 400))::numeric AS x",
                None,
            ),
        },
    )

    report = run_eval(
        questions,
        executor=executor,
        runner=runner,
        benchmark_name="comparator-checks",
    )

    outcomes_by_id = {r.id: r.outcome for r in report.results}
    assert outcomes_by_id == {
        "multiset_order_ignored": "exact_match",
        "multiset_multiplicity": "wrong_result",
        "ordered_mismatch": "wrong_result",
        "ordered_match": "exact_match",
        "numeric_within_tolerance": "exact_match",
        "numeric_exceeds_tolerance": "wrong_result",
        "multiset_numeric_tolerance": "exact_match",
        "pg_types_match": "exact_match",
        "bool_not_int": "wrong_result",
        "null_not_empty_str": "wrong_result",
        "naive_timestamp_and_jsonb": "exact_match",
        "naive_vs_aware_timestamp": "wrong_result",
        "date_vs_timestamp": "wrong_result",
        "multi_numeric_bipartite_match": "exact_match",
        "finite_not_infinity": "wrong_result",
    }


def test_run_eval_raises_on_broken_oracle(executor: DatabaseExecutor) -> None:
    broken = (
        BenchmarkQuestion(
            id="q_broken_oracle",
            question="Question avec oracle cassé",
            oracle_sql="SELECT unknown_column FROM users",
        ),
    )
    runner = _runner_from_sql_map(
        executor,
        {"Question avec oracle cassé": ("SELECT 1", None)},
    )

    with pytest.raises(OracleExecutionError, match="q_broken_oracle"):
        run_eval(broken, executor=executor, runner=runner)


def test_full_benchmark_structure_and_all_oracles_valid_on_small(
    executor: DatabaseExecutor,
) -> None:
    benchmark = load_benchmark()

    assert 25 <= len(benchmark.questions) <= 30
    ids = [q.id for q in benchmark.questions]
    assert len(ids) == len(set(ids))
    assert all(len(q.tags) >= 1 for q in benchmark.questions)

    difficulties = {q.difficulty for q in benchmark.questions}
    assert difficulties == {"easy", "medium", "hard"}

    unanswerable = [q for q in benchmark.questions if q.unanswerable]
    answerable = [q for q in benchmark.questions if not q.unanswerable]
    ordered = [q for q in answerable if q.ordered]
    all_tags = {tag for q in benchmark.questions for tag in q.tags}

    assert len(unanswerable) == 3
    unanswerable_tags = {tag for q in unanswerable for tag in q.tags}
    assert {"unanswerable", "secret", "absent_data"}.issubset(unanswerable_tags)
    assert len(ordered) >= 2

    required_tags = {
        "simple",
        "multi_join",
        "completed_investments",
        "denormalized_trap",
        "multi_currency",
        "jsonb_fallback",
        "membership_tier",
        "subscriptions",
        "wallet_fiat_vs_tokens",
        "fiat_vs_payouts",
        "kyc",
        "events",
        "members_vs_admins",
        "ordered",
        "unanswerable",
    }
    assert required_tags.issubset(all_tags), (
        f"Missing required benchmark tags: {sorted(required_tags - all_tags)}"
    )

    # Every one of the 17 authorized tables must appear in a FROM or JOIN clause
    combined_oracle_sql = "\n".join(q.oracle_sql or "" for q in answerable)
    missing_tables = [
        table
        for table in sorted(AUTHORIZED_17_TABLES)
        if re.search(rf"\b(?:FROM|JOIN)\s+{table}\b", combined_oracle_sql, re.IGNORECASE)
        is None
    ]
    assert missing_tables == [], f"Authorized tables not covered by any oracle: {missing_tables}"

    # The 18th table (two_factor_auths, secret) must be covered by an impossible question
    assert any(
        "two_factor_auths" in q.notes or "2FA" in q.question for q in unanswerable
    )

    oracle_rows_by_id = assert_benchmark_oracles_valid(
        executor, benchmark, profile="small"
    )

    # Spot-check independent domain truths from small seed
    assert oracle_rows_by_id["q01_member_count"] == ((55,),)

    tier_rows = dict(oracle_rows_by_id["q02_members_by_tier"])
    assert sum(int(v) for v in tier_rows.values()) == 55  # type: ignore[arg-type]
    assert "Bronze" in tier_rows

    assert len(oracle_rows_by_id["q03_gamification_config_list"]) == 5

    currency_rows = dict(oracle_rows_by_id["q08_invested_amount_by_currency"])
    assert set(currency_rows.keys()) == {"CAD", "EUR", "USD"}
    assert all(isinstance(v, Decimal) and v > 0 for v in currency_rows.values())

    fallback_rows = {
        int(r[0]): r[1] for r in oracle_rows_by_id["q09_projects_without_french_title"]  # type: ignore[arg-type]
    }
    assert set(fallback_rows.keys()) == {22, 23, 24}
    assert fallback_rows[22] == "Global Venture #22 (real_estate)"

    upcoming_events = {
        int(r[0]): r[2] for r in oracle_rows_by_id["q10_upcoming_events_multilingual_titles"]  # type: ignore[arg-type]
    }
    assert upcoming_events[12] == "North America Investor Summit #12"
    assert upcoming_events[6] == "Webinaire Crowd-Investing #6"

    desync_rows = oracle_rows_by_id["q19_desynced_projects"]
    assert {int(r[0]) for r in desync_rows} == {1, 2, 3, 4}  # type: ignore[arg-type]
    for row in desync_rows:
        assert row[3] - row[4] == Decimal("1500.00")  # type: ignore[operator]

    top5_cad = oracle_rows_by_id["q20_top5_investors_cad"]
    assert len(top5_cad) == 5
    cad_totals = [r[3] for r in top5_cad]
    assert cad_totals == sorted(cad_totals, reverse=True)

    top5_cad_projects = oracle_rows_by_id[
        "q22_top5_funded_projects_cad_by_completed_investments"
    ]
    assert len(top5_cad_projects) == 5
    cad_project_totals = [r[2] for r in top5_cad_projects]
    assert cad_project_totals == sorted(cad_project_totals, reverse=True)

    # End-to-end perfect run through run_eval using each oracle / refusal as the predicted response
    perfect_map: dict[str, tuple[str | None, str | None]] = {
        q.question: (
            (None, "Question impossible : donnée absente ou secrète interdite.")
            if q.unanswerable
            else (q.oracle_sql, None)
        )
        for q in benchmark.questions
    }
    report = run_eval(
        benchmark.questions,
        executor=executor,
        runner=_runner_from_sql_map(executor, perfect_map),
        benchmark_name=benchmark.name,
    )
    assert report.summary.exact_match_count == len(benchmark.questions)
    assert report.summary.exact_match_rate == 1.0
    assert required_tags.issubset(set(report.summary.tag_breakdown.keys()))
    assert all(
        stats.exact_match_rate == 1.0 for stats in report.summary.tag_breakdown.values()
    )


def test_run_eval_persists_timestamped_json_report_without_collisions(
    executor: DatabaseExecutor,
    tmp_path: Path,
) -> None:
    questions = (
        BenchmarkQuestion(
            id="q_ok",
            question="Combien de membres ?",
            oracle_sql="SELECT COUNT(*) FROM users WHERE role = 'member'",
            difficulty="easy",
            tags=("simple", "members"),
        ),
        BenchmarkQuestion(
            id="q_fail",
            question="Combien d'admins ?",
            oracle_sql="SELECT COUNT(*) FROM users WHERE role = 'admin'",
            difficulty="easy",
            tags=("simple",),
        ),
    )
    runner = _runner_from_sql_map(
        executor,
        {
            "Combien de membres ?": ("SELECT COUNT(*) FROM users WHERE role = 'member'", None),
            "Combien d'admins ?": ("SELECT COUNT(*) FROM users", None),
        },
        model="scripted-json-test",
    )

    report1 = run_eval(
        questions,
        executor=executor,
        runner=runner,
        mode="baseline",
        with_glossary=False,
        seed_profile="small",
        benchmark_name="persist-test",
        git_revision="abc1234",
        output_dir=tmp_path,
    )
    report2 = run_eval(
        questions,
        executor=executor,
        runner=runner,
        mode="baseline",
        with_glossary=False,
        seed_profile="small",
        benchmark_name="persist-test",
        git_revision="abc1234",
        output_dir=tmp_path,
    )

    assert report1.report_path is not None
    assert report2.report_path is not None
    assert report1.report_path.exists()
    assert report2.report_path.exists()
    assert report1.report_path != report2.report_path
    assert report1.report_path.suffix == ".json"

    raw = json.loads(report1.report_path.read_text(encoding="utf-8"))
    assert raw["schema_version"] == 1
    assert raw["timestamp_utc"].endswith("Z")
    assert "report_path" not in raw
    assert raw["config"] == {
        "mode": "baseline",
        "model": "scripted-json-test",
        "with_glossary": False,
        "seed_profile": "small",
        "git_revision": "abc1234",
        "benchmark_name": "persist-test",
    }
    assert raw["summary"]["total_questions"] == 2
    assert raw["summary"]["exact_match_count"] == 1
    assert raw["summary"]["exact_match_rate"] == 0.5
    assert raw["summary"]["outcome_counts"]["exact_match"] == 1
    assert raw["summary"]["outcome_counts"]["wrong_result"] == 1
    assert raw["summary"]["total_prompt_tokens"] == 200
    assert raw["summary"]["total_completion_tokens"] == 50
    assert raw["summary"]["tag_breakdown"] == {
        "members": {
            "total": 1,
            "exact_match_count": 1,
            "exact_match_rate": 1.0,
            "outcome_counts": {
                "exact_match": 1,
                "syntax_or_runtime_error": 0,
                "safety_violation": 0,
                "empty_result": 0,
                "wrong_result": 0,
                "unanswerable_hallucination": 0,
                "false_refusal": 0,
            },
        },
        "simple": {
            "total": 2,
            "exact_match_count": 1,
            "exact_match_rate": 0.5,
            "outcome_counts": {
                "exact_match": 1,
                "syntax_or_runtime_error": 0,
                "safety_violation": 0,
                "empty_result": 0,
                "wrong_result": 1,
                "unanswerable_hallucination": 0,
                "false_refusal": 0,
            },
        },
    }
    assert sorted(report1.summary.tag_breakdown.keys()) == ["members", "simple"]
    assert report1.summary.tag_breakdown["simple"].exact_match_count == 1
    assert report1.summary.tag_breakdown["simple"].total == 2
    assert [entry["id"] for entry in raw["results"]] == ["q_ok", "q_fail"]
    assert [entry["outcome"] for entry in raw["results"]] == ["exact_match", "wrong_result"]
    assert raw["results"][0]["predicted_row_count"] == 1
    assert raw["results"][0]["oracle_row_count"] == 1
