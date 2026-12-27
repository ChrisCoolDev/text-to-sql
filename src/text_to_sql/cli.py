"""CLI entrypoint seam (Seam 4): seed and ask commands."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable, Sequence
from typing import Any, Literal, TextIO

from text_to_sql.ask import AskResult, ask
from text_to_sql.config import Settings, load_settings
from text_to_sql.db import DatabaseExecutor
from text_to_sql.llm import GeminiClient, LLMClient, LLMError
from text_to_sql.seed import seed_database

LLMFactory = Callable[[Settings, str | None], LLMClient]


def _default_llm_factory(settings: Settings, model_override: str | None) -> LLMClient:
    return GeminiClient(
        api_key=settings.gemini_api_key,
        model=model_override or settings.gemini_model,
    )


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

    tokens = (
        f"tokens={result.prompt_tokens}/{result.completion_tokens}"
        if result.prompt_tokens is not None or result.completion_tokens is not None
        else "tokens=n/a"
    )
    steps_summary = ", ".join(
        f"{step.kind}({step.latency_ms:.1f}ms, ok={step.ok})"
        for step in result.trace
    )
    print(
        f"\nTrace: mode={result.mode} model={result.model} "
        f"latency={result.latency_ms:.1f}ms {tokens} steps=[{steps_summary}]",
        file=stdout,
    )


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
        choices=("small",),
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
        choices=("baseline",),
        default="baseline",
        help="Mode d'exécution",
    )
    ask_parser.add_argument(
        "--model",
        default=None,
        help="Identifiant du modèle LLM (par défaut GEMINI_MODEL)",
    )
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
    cfg = settings if settings is not None else load_settings()

    if args.command == "seed":
        profile: Literal["small"] = args.profile
        report = seed_database(db=cfg.db, profile=profile)
        print(
            f"Seed profile={report.profile} total_rows={report.total_rows}",
            file=stdout,
        )
        for table, count in report.table_counts.items():
            fp = report.table_fingerprints[table][:16]
            print(f"  {table:21s} rows={count:4d} sha256={fp}", file=stdout)
        return 0

    if args.command == "ask":
        factory = llm_factory if llm_factory is not None else _default_llm_factory
        try:
            llm = factory(cfg, args.model)
        except ValueError as exc:
            print(f"Erreur de configuration : {exc}", file=stderr)
            return 2

        executor = DatabaseExecutor(
            readonly_dsn=cfg.db.readonly_dsn,
            statement_timeout_ms=cfg.db.statement_timeout_ms,
        )
        try:
            result = ask(args.question, executor=executor, llm=llm, mode=args.mode)
        except LLMError as exc:
            print(f"Erreur LLM : {exc}", file=stderr)
            return 1

        _print_ask_result(result, stdout=stdout, stderr=stderr)
        return 0 if result.ok else 1

    return 2


def main(argv: Sequence[str] | None = None) -> None:
    code = run_cli(argv if argv is not None else sys.argv[1:])
    raise SystemExit(code)
