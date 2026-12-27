"""Integration tests at Seams 1 & 4 for the large deterministic seed profile (350k-500k rows via COPY)."""

from __future__ import annotations

import io
import json
from pathlib import Path

import psycopg
from psycopg import sql

from tests.domain_assertions import assert_domain_traps_and_invariants
from tests.expected_schema import ALL_18_TABLES
from tests.fakes import ScriptedLLM
from text_to_sql.cli import run_cli
from text_to_sql.config import Settings
from text_to_sql.db import DatabaseExecutor
from text_to_sql.evaluation import load_benchmark
from text_to_sql.seed import seed_database


def test_seed_large_is_deterministic_resets_sequences_and_preserves_domain_traps(
    settings: Settings,
    tmp_path: Path,
) -> None:
    try:
        # Run 1 (Seam 1): direct seed_database call
        first = seed_database(db=settings.db, profile="large")

        assert first.profile == "large"
        assert set(first.table_counts.keys()) == ALL_18_TABLES
        assert all(count > 0 for count in first.table_counts.values())
        assert 350_000 <= first.total_rows <= 500_000

        # Run 2 (Seam 4): consecutive CLI `seed --profile large` must produce identical counts & hashes
        seed_out, seed_err = io.StringIO(), io.StringIO()
        seed_code = run_cli(
            ["seed", "--profile", "large"],
            settings=settings,
            stdout=seed_out,
            stderr=seed_err,
        )
        assert seed_code == 0
        assert seed_err.getvalue() == ""

        expected_lines = [
            f"Seed profile=large total_rows={first.total_rows}",
            *(
                f"  {table:21s} rows={count:6d} sha256={first.table_fingerprints[table][:16]}"
                for table, count in first.table_counts.items()
            ),
        ]
        assert seed_out.getvalue().splitlines() == expected_lines

        # Verify all 18 serial sequences are advanced to MAX(id)
        with psycopg.connect(settings.db.admin_dsn) as conn:
            with conn.cursor() as cur:
                for table in sorted(ALL_18_TABLES):
                    cur.execute(
                        sql.SQL("SELECT MAX(id) FROM public.{}").format(
                            sql.Identifier(table)
                        )
                    )
                    max_row = cur.fetchone()
                    assert max_row is not None and max_row[0] is not None
                    max_id = int(max_row[0])

                    cur.execute(
                        "SELECT pg_get_serial_sequence(%s, 'id')",
                        (f"public.{table}",),
                    )
                    seq_row = cur.fetchone()
                    assert seq_row is not None and seq_row[0] is not None
                    seq_name = str(seq_row[0])

                    cur.execute(
                        sql.SQL("SELECT last_value, is_called FROM {}").format(
                            sql.SQL(seq_name)
                        )
                    )
                    val_row = cur.fetchone()
                    assert val_row is not None
                    assert int(val_row[0]) == max_id, (
                        f"Sequence for {table} at {val_row[0]}, expected {max_id}"
                    )
                    assert val_row[1] is True

        # Verify all domain traps & invariants through Seam 1 (shared with small profile)
        executor = DatabaseExecutor(
            readonly_dsn=settings.db.readonly_dsn,
            statement_timeout_ms=settings.db.statement_timeout_ms,
        )
        assert_domain_traps_and_invariants(executor)

        # Verify all 4 secret exclusions from ADR 0002 still hold on large profile
        for secret_sql in (
            "SELECT password FROM users LIMIT 1",
            "SELECT remember_token FROM users LIMIT 1",
            "SELECT code FROM two_factor_auths LIMIT 1",
            "SELECT payment_details FROM payout_requests LIMIT 1",
        ):
            blocked = executor.execute_readonly(secret_sql)
            assert not blocked.ok
            assert blocked.error_kind == "safety_violation"

        # Verify CLI `eval --seed-profile large` executes all core oracles within 5s timeout on large
        benchmark = load_benchmark()
        ok_answers = [
            "REFUSAL: secret" if q.unanswerable else (q.oracle_sql or "")
            for q in benchmark.questions
        ]
        eval_out, eval_err = io.StringIO(), io.StringIO()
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
        assert "8/8" in eval_out.getvalue()

        json_files = list(tmp_path.glob("*.json"))
        assert len(json_files) == 1
        payload = json.loads(json_files[0].read_text(encoding="utf-8"))
        assert payload["config"]["seed_profile"] == "large"
        assert payload["summary"]["exact_match_count"] == 8
    finally:
        # Always restore the small dataset so session-scoped fixtures remain intact
        seed_database(db=settings.db, profile="small")
