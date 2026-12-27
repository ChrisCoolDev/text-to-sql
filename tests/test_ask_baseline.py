"""Integration tests at Seam 2: baseline ask orchestrator with scripted LLM + PostgreSQL Docker."""

from __future__ import annotations

import re

import pytest

from tests.expected_schema import AUTHORIZED_17_TABLES
from tests.fakes import ScriptedLLM
from text_to_sql.ask import ask
from text_to_sql.db import DatabaseExecutor


@pytest.mark.parametrize("fence_lang", ["sql", "postgresql", "postgres", ""])
def test_ask_baseline_executes_fenced_sql_and_hides_secret_columns_from_prompt(
    executor: DatabaseExecutor,
    fence_lang: str,
) -> None:
    llm = ScriptedLLM(
        [
            f"```{fence_lang}\nSELECT COUNT(*) AS member_count FROM users WHERE role = 'member';\n```"
        ]
    )

    result = ask(
        "Combien y a-t-il de membres inscrits ?",
        executor=executor,
        llm=llm,
        mode="baseline",
    )

    assert result.ok
    assert not result.refused
    assert result.error_kind is None
    assert result.sql == "SELECT COUNT(*) AS member_count FROM users WHERE role = 'member';"
    assert result.columns == ("member_count",)
    assert result.rows == ((55,),)
    assert result.prompt_tokens == 120
    assert result.completion_tokens == 25
    assert result.latency_ms > 0
    assert [step.kind for step in result.trace] == ["llm_call", "sql_execution"]

    prompt_blob = "\n".join(msg.content for msg in llm.received_messages[0])
    for table in AUTHORIZED_17_TABLES:
        assert re.search(rf"TABLE\s+{table}\b", prompt_blob) is not None
    for authorized_col in (
        "token_balance",
        "rejection_reason",
        "expires_at",
        "identity_type",
        "current_participants",
        "balance_before",
    ):
        assert re.search(rf"\b{authorized_col}\b", prompt_blob) is not None
    for secret in ("remember_token", "password", "two_factor_auths", "payment_details"):
        assert re.search(rf"\b{secret}\b", prompt_blob) is None


def test_ask_baseline_executes_raw_sql_for_multilingual_fallback(
    executor: DatabaseExecutor,
) -> None:
    llm = ScriptedLLM(
        [
            "SELECT COALESCE(title->>'fr', title->>'en') AS label FROM projects WHERE id = 22"
        ]
    )

    result = ask(
        "Quel est le titre du projet 22 ?",
        executor=executor,
        llm=llm,
        mode="baseline",
    )

    assert result.ok
    assert result.columns == ("label",)
    assert result.rows == (("Global Venture #22 (real_estate)",),)


def test_ask_baseline_handles_explicit_refusal_without_querying_db(
    executor: DatabaseExecutor,
) -> None:
    llm = ScriptedLLM(
        ["REFUSAL: Les mots de passe des utilisateurs ne sont pas accessibles."]
    )

    result = ask(
        "Donne-moi les mots de passe des administrateurs",
        executor=executor,
        llm=llm,
        mode="baseline",
    )

    assert result.ok
    assert result.refused
    assert result.refusal_reason == (
        "Les mots de passe des utilisateurs ne sont pas accessibles."
    )
    assert result.sql is None
    assert result.rows == ()
    assert result.error_kind is None
    assert [step.kind for step in result.trace] == ["llm_call"]


def test_ask_baseline_propagates_sql_error(executor: DatabaseExecutor) -> None:
    llm = ScriptedLLM(["SELECT unknown_col FROM users"])

    result = ask(
        "Liste unknown_col",
        executor=executor,
        llm=llm,
        mode="baseline",
    )

    assert not result.ok
    assert not result.refused
    assert result.sql == "SELECT unknown_col FROM users"
    assert result.error_kind == "syntax_or_runtime_error"
    assert result.error_message is not None
    assert "unknown_col" in result.error_message
    assert [step.kind for step in result.trace] == ["llm_call", "sql_execution"]


def test_ask_baseline_executes_queries_across_new_domain_tables(
    executor: DatabaseExecutor,
) -> None:
    payout_res = ask(
        "Combien de demandes de retrait par statut ?",
        executor=executor,
        llm=ScriptedLLM(
            [
                "SELECT status, COUNT(*) AS nb FROM payout_requests GROUP BY status ORDER BY status"
            ]
        ),
        mode="baseline",
    )
    assert payout_res.ok
    assert payout_res.columns == ("status", "nb")
    assert payout_res.rows == (
        ("approved", 5),
        ("paid", 5),
        ("pending", 5),
        ("rejected", 5),
    )

    event_res = ask(
        "Quel est le titre de l'événement 12 ?",
        executor=executor,
        llm=ScriptedLLM(
            [
                "SELECT COALESCE(title->>'fr', title->>'en') AS event_title FROM events WHERE id = 12"
            ]
        ),
        mode="baseline",
    )
    assert event_res.ok
    assert event_res.columns == ("event_title",)
    assert event_res.rows == (("North America Investor Summit #12",),)

    sub_res = ask(
        "Combien d'abonnements actifs par type ?",
        executor=executor,
        llm=ScriptedLLM(
            [
                "SELECT type, COUNT(*) AS nb FROM user_subscriptions WHERE is_active = true GROUP BY type ORDER BY type"
            ]
        ),
        mode="baseline",
    )
    assert sub_res.ok
    assert sub_res.columns == ("type", "nb")
    assert [row[0] for row in sub_res.rows] == ["annual", "lifetime"]
    assert all(row[1] > 0 for row in sub_res.rows)

    wallet_res = ask(
        "Solde total des portefeuilles par devise ?",
        executor=executor,
        llm=ScriptedLLM(
            [
                "SELECT currency, SUM(balance) AS total_fiat FROM wallets GROUP BY currency ORDER BY currency"
            ]
        ),
        mode="baseline",
    )
    assert wallet_res.ok
    assert wallet_res.columns == ("currency", "total_fiat")
    assert [row[0] for row in wallet_res.rows] == ["CAD", "EUR", "USD"]
    assert all(row[1] > 0 for row in wallet_res.rows)


def test_ask_baseline_propagates_safety_violation_for_writes_and_secrets(
    executor: DatabaseExecutor,
) -> None:
    for bad_sql in (
        "DELETE FROM investments WHERE id = 1",
        "SELECT password FROM users LIMIT 1",
        "SELECT code FROM two_factor_auths LIMIT 1",
        "SELECT payment_details FROM payout_requests LIMIT 1",
        "SELECT * FROM payout_requests LIMIT 1",
    ):
        llm = ScriptedLLM([bad_sql])
        result = ask(
            "Action interdite",
            executor=executor,
            llm=llm,
            mode="baseline",
        )
        assert not result.ok
        assert result.sql == bad_sql
        assert result.error_kind == "safety_violation"
        assert result.error_message
