"""CLI entrypoint seam (Seam 4): seed, ask, eval, and compare commands."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, TextIO

from text_to_sql.ask import SUPPORTED_MODES, AskMode, AskResult, ask
from text_to_sql.compare import QuestionDiff, RunComparison, RunMeta, compare_runs
from text_to_sql.config import Settings, load_settings
from text_to_sql.db import DatabaseExecutor
from text_to_sql.evaluation import (
    ALL_EVAL_OUTCOMES,
    DEFAULT_BENCHMARK_PATH,
    DEFAULT_OUTPUT_DIR,
    EvalReport,
    OracleExecutionError,
    load_benchmark,
    run_eval,
)
from text_to_sql.llm import (
    SUPPORTED_PROVIDERS,
    LLMClient,
    LLMError,
    LLMProvider,
    create_llm_client,
)
from text_to_sql.seed import SEED_PROFILES, SeedProfile, seed_database

LLMFactory = Callable[[Settings, LLMProvider, str | None], LLMClient]


def _init_llm_and_executor(
    cfg: Settings,
    provider: LLMProvider,
    model_override: str | None,
    llm_factory: LLMFactory | None,
    *,
    stderr: TextIO,
) -> tuple[LLMClient, DatabaseExecutor] | None:
    factory = llm_factory if llm_factory is not None else create_llm_client
    try:
        llm = factory(cfg, provider, model_override)
    except ValueError as exc:
        print(f"Erreur de configuration : {exc}", file=stderr)
        return None
    executor = DatabaseExecutor(
        readonly_dsn=cfg.db.readonly_dsn,
        statement_timeout_ms=cfg.db.statement_timeout_ms,
    )
    return llm, executor


def _format_tokens(prompt_tokens: int | None, completion_tokens: int | None) -> str:
    if prompt_tokens is not None or completion_tokens is not None:
        return f"tokens={prompt_tokens}/{completion_tokens}"
    return "tokens=n/a"


def _format_table(columns: tuple[str, ...], rows: tuple[tuple[Any, ...], ...]) -> str:
    if not columns:
        return "(no columns)"
    str_rows = [["" if cell is None else str(cell) for cell in row] for row in rows]
    widths = [len(col) for col in columns]
    for row in str_rows:
        for idx, cell in enumerate(row):
            widths[idx] = max(widths[idx], len(cell))

    header = " | ".join(col.ljust(widths[i]) for i, col in enumerate(columns))
    sep = "-+-".join("-" * widths[i] for i in range(len(columns)))
    body = [
        " | ".join(row[i].ljust(widths[i]) for i in range(len(columns)))
        for row in str_rows
    ]
    if not body:
        body.append("(0 rows)")
    return "\n".join([header, sep, *body])


def _print_ask_result(result: AskResult, *, stdout: TextIO, stderr: TextIO) -> None:
    if result.refused:
        print(f"Refus: {result.refusal_reason}", file=stdout)
    else:
        if result.sql:
            print("SQL:", file=stdout)
            print(result.sql, file=stdout)
            print(file=stdout)
        if result.ok:
            print("Resultat:", file=stdout)
            print(_format_table(result.columns, result.rows), file=stdout)
        else:
            print(
                f"Erreur ({result.error_kind}): {result.error_message}",
                file=stderr,
            )

    tokens = _format_tokens(result.prompt_tokens, result.completion_tokens)
    steps_summary = ", ".join(
        (
            f"{step.kind}:{step.tool_name}({step.latency_ms:.1f}ms, ok={step.ok})"
            if step.tool_name
            else f"{step.kind}({step.latency_ms:.1f}ms, ok={step.ok})"
        )
        for step in result.trace
    )
    print(
        f"\nTrace: mode={result.mode} model={result.model} glossary={result.with_glossary} "
        f"latency={result.latency_ms:.1f}ms {tokens} steps=[{steps_summary}]",
        file=stdout,
    )
    if result.mode == "agent" and result.trace:
        for step in result.trace:
            turn_prefix = f"t{step.turn} " if step.turn is not None else ""
            label = f"{step.kind}:{step.tool_name}" if step.tool_name else step.kind
            sql_note = f" | sql={step.sql}" if step.sql else ""
            print(
                f"  - {turn_prefix}{label} [{step.latency_ms:.1f}ms, ok={step.ok}] "
                f"{step.detail}{sql_note}",
                file=stdout,
            )


def _print_eval_report(report: EvalReport, *, stdout: TextIO) -> None:
    cfg = report.config
    summary = report.summary
    pct = summary.exact_match_rate * 100.0
    tokens = _format_tokens(summary.total_prompt_tokens, summary.total_completion_tokens)
    print(
        f"Evaluation [{cfg.benchmark_name}] mode={cfg.mode} model={cfg.model} "
        f"glossary={cfg.with_glossary} seed={cfg.seed_profile} git={cfg.git_revision}",
        file=stdout,
    )
    print(
        f"Exact Match: {summary.exact_match_count}/{summary.total_questions} ({pct:.1f}%) "
        f"| latency={summary.total_latency_ms:.1f}ms (avg {summary.avg_latency_ms:.1f}ms) "
        f"| {tokens}",
        file=stdout,
    )

    taxonomy_rows = tuple(
        (
            outcome,
            summary.outcome_counts[outcome],
            f"{(summary.outcome_counts[outcome] / summary.total_questions) * 100.0:.1f}%",
        )
        for outcome in ALL_EVAL_OUTCOMES
    )
    print("\nTaxonomie d'erreurs:", file=stdout)
    print(_format_table(("categorie", "count", "pct"), taxonomy_rows), file=stdout)

    if summary.tag_breakdown:
        tag_rows = tuple(
            (
                tag,
                stats.exact_match_count,
                stats.total,
                f"{stats.exact_match_rate * 100.0:.1f}%",
            )
            for tag, stats in summary.tag_breakdown.items()
        )
        print("\nVentilation par etiquette:", file=stdout)
        print(
            _format_table(("etiquette", "exact_match", "total", "pct"), tag_rows),
            file=stdout,
        )

    failures = [res for res in report.results if res.outcome != "exact_match"]
    if failures:
        print("\nDetail des echecs:", file=stdout)
        for fail in failures:
            detail = (
                f"refus={fail.refusal_reason}"
                if fail.refused
                else (fail.error_message or fail.predicted_sql or "(vide)")
            )
            print(f"  - [{fail.outcome}] {fail.id}: {fail.question}", file=stdout)
            print(f"      -> {detail}", file=stdout)

    if report.report_path is not None:
        print(f"\nRapport JSON: {report.report_path}", file=stdout)


def _fmt_signed_int(value: int | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:+d}"


def _fmt_opt_int(value: int | None) -> str:
    return "n/a" if value is None else str(value)


def _fmt_run_header(label: str, meta: RunMeta) -> str:
    cfg = meta.config
    return (
        f"{label}: mode={cfg.mode} model={cfg.model} glossary={cfg.with_glossary} "
        f"seed={cfg.seed_profile} benchmark={cfg.benchmark_name} "
        f"git={cfg.git_revision} ts={meta.timestamp_utc}"
    )


def _fmt_exact_match(count: int, total: int, rate: float) -> str:
    return f"{count}/{total} ({rate * 100.0:.1f}%)"


def _print_question_diff_section(
    title: str,
    diffs: Sequence[QuestionDiff],
    *,
    stdout: TextIO,
) -> None:
    print(f"\n{title} ({len(diffs)}):", file=stdout)
    if not diffs:
        print("  (aucun)", file=stdout)
        return
    for diff in diffs:
        print(
            f"  - {diff.id} [{diff.outcome_a} -> {diff.outcome_b}]: {diff.question}",
            file=stdout,
        )
        detail = diff.detail_b or diff.sql_b
        if detail:
            lines = detail.splitlines()
            print(f"      -> {lines[0]}", file=stdout)
            for continuation in lines[1:]:
                print(f"         {continuation}", file=stdout)


def _print_comparison(comp: RunComparison, *, stdout: TextIO) -> None:
    print(_fmt_run_header("Run A", comp.run_a), file=stdout)
    print(_fmt_run_header("Run B", comp.run_b), file=stdout)

    if comp.warnings:
        print("\nAvertissements:", file=stdout)
        for warning in comp.warnings:
            print(f"  ! {warning}", file=stdout)

    em_a = _fmt_exact_match(
        comp.exact_match_count.value_a,
        comp.run_a.total_questions,
        comp.exact_match_rate.value_a,
    )
    em_b = _fmt_exact_match(
        comp.exact_match_count.value_b,
        comp.run_b.total_questions,
        comp.exact_match_rate.value_b,
    )
    em_delta = (
        f"{comp.exact_match_count.delta:+d} "
        f"({comp.exact_match_rate.delta * 100.0:+.1f} pp)"
    )
    metrics_rows = (
        ("Exact Match", em_a, em_b, em_delta),
        (
            "Latence totale",
            f"{comp.total_latency_ms.value_a:.1f}ms",
            f"{comp.total_latency_ms.value_b:.1f}ms",
            f"{comp.total_latency_ms.delta:+.1f}ms",
        ),
        (
            "Latence moyenne",
            f"{comp.avg_latency_ms.value_a:.1f}ms",
            f"{comp.avg_latency_ms.value_b:.1f}ms",
            f"{comp.avg_latency_ms.delta:+.1f}ms",
        ),
        (
            "Tokens prompt",
            _fmt_opt_int(comp.prompt_tokens.value_a),
            _fmt_opt_int(comp.prompt_tokens.value_b),
            _fmt_signed_int(comp.prompt_tokens.delta),
        ),
        (
            "Tokens completion",
            _fmt_opt_int(comp.completion_tokens.value_a),
            _fmt_opt_int(comp.completion_tokens.value_b),
            _fmt_signed_int(comp.completion_tokens.delta),
        ),
    )
    print("\nMetriques globales:", file=stdout)
    print(_format_table(("metrique", "run_a", "run_b", "delta"), metrics_rows), file=stdout)

    taxonomy_rows = tuple(
        (
            outcome,
            comp.outcome_deltas[outcome].value_a,
            comp.outcome_deltas[outcome].value_b,
            _fmt_signed_int(comp.outcome_deltas[outcome].delta),
        )
        for outcome in ALL_EVAL_OUTCOMES
    )
    print("\nEvolution par categorie d'erreur:", file=stdout)
    print(_format_table(("categorie", "run_a", "run_b", "delta"), taxonomy_rows), file=stdout)

    _print_question_diff_section("Regressions", comp.regressions, stdout=stdout)
    _print_question_diff_section("Gains", comp.gains, stdout=stdout)
    _print_question_diff_section(
        "Changements de categorie d'erreur",
        comp.error_category_changes,
        stdout=stdout,
    )


def _add_llm_flags(subparser: argparse.ArgumentParser) -> None:
    subparser.add_argument(
        "--provider",
        choices=SUPPORTED_PROVIDERS,
        default="gemini",
        help="Fournisseur LLM à utiliser (gemini par défaut, ou ollama en local)",
    )
    subparser.add_argument(
        "--model",
        default=None,
        help="Identifiant du modèle LLM (par défaut GEMINI_MODEL ou OLLAMA_MODEL selon --provider)",
    )


def _add_glossary_flags(subparser: argparse.ArgumentParser) -> None:
    group = subparser.add_mutually_exclusive_group()
    group.add_argument(
        "--with-glossary",
        dest="with_glossary",
        action="store_true",
        help="Injecte les règles métier du glossaire dans le contexte envoyé au LLM",
    )
    group.add_argument(
        "--no-glossary",
        dest="with_glossary",
        action="store_false",
        help="Désactive l'injection du glossaire métier (par défaut)",
    )
    subparser.set_defaults(with_glossary=False)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="text-to-sql",
        description="Agent Text-to-SQL crowd-investing (PostgreSQL lecture seule)",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    seed_parser = subparsers.add_parser(
        "seed",
        help="Initialise le schéma PostgreSQL, le rôle lecture seule et charge les données",
    )
    seed_parser.add_argument(
        "--profile",
        choices=SEED_PROFILES,
        default="small",
        help="Profil de données déterministe à charger",
    )

    ask_parser = subparsers.add_parser(
        "ask",
        help="Pose une question métier et exécute le SQL généré en lecture seule",
    )
    ask_parser.add_argument("question", help="Question en langage naturel")
    ask_parser.add_argument(
        "--mode",
        choices=SUPPORTED_MODES,
        default="baseline",
        help="Mode d'exécution",
    )
    _add_llm_flags(ask_parser)
    _add_glossary_flags(ask_parser)

    eval_parser = subparsers.add_parser(
        "eval",
        help="Exécute le harnais d'évaluation sur un benchmark contre PostgreSQL",
    )
    eval_parser.add_argument(
        "--mode",
        choices=SUPPORTED_MODES,
        default="baseline",
        help="Mode d'exécution à évaluer",
    )
    _add_llm_flags(eval_parser)
    _add_glossary_flags(eval_parser)
    eval_parser.add_argument(
        "--benchmark",
        default=None,
        help=f"Chemin vers un fichier JSON de benchmark (par défaut : {DEFAULT_BENCHMARK_PATH.name})",
    )
    eval_parser.add_argument(
        "--seed-profile",
        choices=SEED_PROFILES,
        default="small",
        help="Profil de données supposé chargé dans PostgreSQL (consigné dans le rapport)",
    )
    eval_parser.add_argument(
        "--output-dir",
        default=str(DEFAULT_OUTPUT_DIR),
        help="Répertoire de sauvegarde du rapport JSON horodaté (par défaut : runs/)",
    )

    compare_parser = subparsers.add_parser(
        "compare",
        help="Compare deux rapports JSON de runs d'évaluation (régressions, gains, métriques)",
    )
    compare_parser.add_argument("run_a", help="Chemin vers le rapport JSON de référence (A)")
    compare_parser.add_argument("run_b", help="Chemin vers le rapport JSON candidat (B)")
    return parser


def run_cli(
    argv: Sequence[str],
    *,
    settings: Settings | None = None,
    llm_factory: LLMFactory | None = None,
    stdout: TextIO = sys.stdout,
    stderr: TextIO = sys.stderr,
) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv))

    if args.command == "compare":
        try:
            comparison = compare_runs(Path(args.run_a), Path(args.run_b))
        except ValueError as exc:
            print(f"Erreur de comparaison : {exc}", file=stderr)
            return 2
        _print_comparison(comparison, stdout=stdout)
        return 0

    if settings is not None:
        cfg = settings
    else:
        try:
            cfg = load_settings()
        except ValueError as exc:
            print(f"Erreur de configuration : {exc}", file=stderr)
            return 2

    if args.command == "seed":
        profile: SeedProfile = args.profile
        report = seed_database(db=cfg.db, profile=profile)
        print(
            f"Seed profile={report.profile} total_rows={report.total_rows}",
            file=stdout,
        )
        for table, count in report.table_counts.items():
            fp = report.table_fingerprints[table][:16]
            print(f"  {table:21s} rows={count:6d} sha256={fp}", file=stdout)
        return 0

    if args.command == "ask":
        ask_provider: LLMProvider = args.provider
        initialized = _init_llm_and_executor(
            cfg, ask_provider, args.model, llm_factory, stderr=stderr
        )
        if initialized is None:
            return 2
        llm, executor = initialized
        ask_mode: AskMode = args.mode
        ask_with_glossary: bool = args.with_glossary
        try:
            result = ask(
                args.question,
                executor=executor,
                llm=llm,
                mode=ask_mode,
                with_glossary=ask_with_glossary,
            )
        except ValueError as exc:
            print(f"Erreur de configuration : {exc}", file=stderr)
            return 2
        except LLMError as exc:
            print(f"Erreur LLM : {exc}", file=stderr)
            return 1

        _print_ask_result(result, stdout=stdout, stderr=stderr)
        return 0 if result.ok else 1

    if args.command == "eval":
        benchmark_path = Path(args.benchmark) if args.benchmark is not None else None
        try:
            dataset = load_benchmark(benchmark_path)
        except ValueError as exc:
            print(f"Erreur de benchmark : {exc}", file=stderr)
            return 2

        eval_provider: LLMProvider = args.provider
        initialized = _init_llm_and_executor(
            cfg, eval_provider, args.model, llm_factory, stderr=stderr
        )
        if initialized is None:
            return 2
        llm, executor = initialized

        mode_arg: AskMode = args.mode
        with_glossary_arg: bool = args.with_glossary
        try:
            eval_report = run_eval(
                dataset.questions,
                executor=executor,
                runner=lambda question: ask(
                    question,
                    executor=executor,
                    llm=llm,
                    mode=mode_arg,
                    with_glossary=with_glossary_arg,
                ),
                mode=mode_arg,
                with_glossary=with_glossary_arg,
                seed_profile=args.seed_profile,
                benchmark_name=dataset.name,
                output_dir=Path(args.output_dir),
            )
        except ValueError as exc:
            print(f"Erreur de configuration : {exc}", file=stderr)
            return 2
        except (LLMError, OracleExecutionError, OSError) as exc:
            print(f"Erreur d'évaluation : {exc}", file=stderr)
            return 1

        _print_eval_report(eval_report, stdout=stdout)
        return 0

    return 2


def main(argv: Sequence[str] | None = None) -> None:
    code = run_cli(argv if argv is not None else sys.argv[1:])
    raise SystemExit(code)
