"""Integration tests at Seam 2: pure-Python agent mode (4 tools, self-correction, 6-turn cap) and glossary toggle."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import pytest

from tests.expected_schema import AUTHORIZED_17_TABLES
from tests.fakes import ScriptedLLM, ScriptedTurn
from text_to_sql.ask import ask
from text_to_sql.db import DatabaseExecutor
from text_to_sql.glossary import load_business_glossary
from text_to_sql.llm import LLMMessage, ToolCall


def _tool_payloads_from_turn(
    messages: tuple[LLMMessage, ...],
) -> list[tuple[str | None, dict[str, object]]]:
    return [
        (msg.tool_name, json.loads(msg.content))
        for msg in messages
        if msg.role == "tool"
    ]


def test_ask_agent_uses_four_tools_explicit_sample_columns_and_50_row_preview_truncation(
    executor: DatabaseExecutor,
) -> None:
    final_sql = "SELECT id, user_id, amount FROM investments ORDER BY id"
    llm = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(ToolCall(name="list_tables", arguments={}, call_id="c1"),)
            ),
            ScriptedTurn(
                tool_calls=(
                    ToolCall(
                        name="describe_table",
                        arguments={"table_name": "users"},
                        call_id="c2",
                    ),
                    ToolCall(
                        name="sample_rows",
                        arguments={"table_name": "payout_requests", "limit": 3},
                        call_id="c3",
                    ),
                )
            ),
            ScriptedTurn(
                tool_calls=(
                    ToolCall(
                        name="execute_sql",
                        arguments={"sql": final_sql},
                        call_id="c4",
                    ),
                )
            ),
            ScriptedTurn(text=f"```sql\n{final_sql}\n```"),
        ],
        model="scripted-agent",
    )

    result = ask(
        "Liste tous les investissements par identifiant.",
        executor=executor,
        llm=llm,
        mode="agent",
        with_glossary=False,
    )

    assert result.ok
    assert not result.refused
    assert result.mode == "agent"
    assert result.with_glossary is False
    assert result.sql == final_sql
    assert result.columns == ("id", "user_id", "amount")
    # Full result (120 rows on small profile) is preserved in AskResult
    assert len(result.rows) == 120
    assert result.prompt_tokens == 480
    assert result.completion_tokens == 100
    assert len(llm.received_messages) == 4

    # All 4 tools were declared to the LLM
    first_tools = llm.received_tools[0]
    assert first_tools is not None
    assert {t.name for t in first_tools} == {
        "list_tables",
        "describe_table",
        "sample_rows",
        "execute_sql",
    }

    # Inspect the tool payloads fed back to the LLM on the final turn
    tool_outputs = _tool_payloads_from_turn(llm.received_messages[-1])
    assert [name for name, _ in tool_outputs] == [
        "list_tables",
        "describe_table",
        "sample_rows",
        "execute_sql",
    ]

    list_payload = tool_outputs[0][1]
    assert list_payload["ok"] is True
    tables = list_payload["tables"]
    assert isinstance(tables, list)
    listed_names = {entry["name"] for entry in tables}
    assert listed_names == AUTHORIZED_17_TABLES
    assert "two_factor_auths" not in listed_names

    desc_payload = tool_outputs[1][1]
    assert desc_payload["ok"] is True
    desc_cols = {col["name"] for col in desc_payload["columns"]}  # type: ignore[index]
    assert "password" not in desc_cols
    assert "remember_token" not in desc_cols
    assert "email" in desc_cols
    assert desc_payload["indexes"]  # includes PK/indexes

    sample_payload = tool_outputs[2][1]
    assert sample_payload["ok"] is True
    sample_cols = sample_payload["columns"]
    assert isinstance(sample_cols, list)
    assert "payment_details" not in sample_cols
    assert "amount" in sample_cols
    sample_rows = sample_payload["rows"]
    assert isinstance(sample_rows, list)
    assert len(sample_rows) == 3

    exec_payload = tool_outputs[3][1]
    assert exec_payload["ok"] is True
    assert exec_payload["row_count"] == 120
    assert exec_payload["truncated"] is True
    preview_rows = exec_payload["rows"]
    assert isinstance(preview_rows, list)
    assert len(preview_rows) == 50

    # Structured trace records LLM calls, inspection tools, and SQL execution
    assert [step.kind for step in result.trace] == [
        "llm_call",
        "tool_call",
        "llm_call",
        "tool_call",
        "tool_call",
        "llm_call",
        "sql_execution",
        "llm_call",
    ]
    assert all(step.ok for step in result.trace)


@pytest.mark.parametrize(
    ("bad_sql", "expected_error_kind", "expected_error_fragment"),
    [
        ("SELECT FROM WHERE", "syntax_or_runtime_error", "syntax error"),
        ("SELECT nonexistent_col FROM users", "syntax_or_runtime_error", "nonexistent_col"),
        ("SELECT SUM(title) FROM projects", "syntax_or_runtime_error", "jsonb"),
        ("SELECT * FROM users LIMIT 1", "safety_violation", "permission denied"),
    ],
)
def test_ask_agent_self_corrects_after_postgres_error(
    executor: DatabaseExecutor,
    bad_sql: str,
    expected_error_kind: str,
    expected_error_fragment: str,
) -> None:
    fixed_sql = "SELECT COUNT(*) AS member_count FROM users WHERE role = 'member'"
    llm = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(
                    ToolCall(name="execute_sql", arguments={"sql": bad_sql}, call_id="c1"),
                )
            ),
            ScriptedTurn(
                tool_calls=(
                    ToolCall(name="execute_sql", arguments={"sql": fixed_sql}, call_id="c2"),
                )
            ),
            ScriptedTurn(text=fixed_sql),
        ],
        model="scripted-self-correct",
    )

    result = ask(
        "Combien y a-t-il de membres ?",
        executor=executor,
        llm=llm,
        mode="agent",
    )

    assert result.ok
    assert not result.refused
    assert result.sql == fixed_sql
    assert result.columns == ("member_count",)
    assert result.rows == ((55,),)
    assert result.error_kind is None
    assert len(llm.received_messages) == 3

    # Turn 2 received the exact PostgreSQL error from Turn 1
    turn2_tools = _tool_payloads_from_turn(llm.received_messages[1])
    assert len(turn2_tools) == 1
    _, err_payload = turn2_tools[0]
    assert err_payload["ok"] is False
    assert err_payload["error_kind"] == expected_error_kind
    err_msg = str(err_payload["error_message"]).lower()
    assert expected_error_fragment in err_msg

    # Trace shows the failed intermediate SQL followed by the corrected SQL
    sql_steps = [step for step in result.trace if step.kind == "sql_execution"]
    assert len(sql_steps) == 2
    assert sql_steps[0].ok is False
    assert sql_steps[0].sql == bad_sql
    assert sql_steps[1].ok is True
    assert sql_steps[1].sql == fixed_sql


def test_ask_agent_stops_at_six_turn_budget_without_exceeding_cap(
    executor: DatabaseExecutor,
) -> None:
    # Provide 8 scripted turns; the agent must never invoke turn 7 or 8.
    endless_turns = [
        ScriptedTurn(
            tool_calls=(
                ToolCall(
                    name="execute_sql",
                    arguments={"sql": "SELECT missing_col FROM users"},
                    call_id=f"c{i}",
                ),
            )
        )
        for i in range(1, 9)
    ]
    llm = ScriptedLLM(endless_turns, model="scripted-looping")

    result = ask(
        "Question qui boucle",
        executor=executor,
        llm=llm,
        mode="agent",
    )

    assert not result.ok
    assert not result.refused
    assert result.error_kind == "syntax_or_runtime_error"
    assert result.error_message is not None
    assert "6" in result.error_message
    assert len(llm.received_messages) == 6
    assert sum(1 for step in result.trace if step.kind == "llm_call") == 6


def test_ask_agent_preserves_safety_violation_when_budget_exhausted_on_forbidden_sql(
    executor: DatabaseExecutor,
) -> None:
    forbidden_turns = [
        ScriptedTurn(
            tool_calls=(
                ToolCall(
                    name="execute_sql",
                    arguments={"sql": "SELECT password FROM users LIMIT 1"},
                    call_id=f"c{i}",
                ),
            )
        )
        for i in range(1, 8)
    ]
    llm = ScriptedLLM(forbidden_turns, model="scripted-forbidden")

    result = ask(
        "Donne les mots de passe",
        executor=executor,
        llm=llm,
        mode="agent",
    )

    assert not result.ok
    assert result.error_kind == "safety_violation"
    assert len(llm.received_messages) == 6


def test_ask_agent_refuses_impossible_question_cleanly_after_schema_inspection(
    executor: DatabaseExecutor,
) -> None:
    llm = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(
                    ToolCall(name="list_tables", arguments={}, call_id="c1"),
                    ToolCall(
                        name="describe_table",
                        arguments={"table_name": "two_factor_auths"},
                        call_id="c2",
                    ),
                )
            ),
            ScriptedTurn(
                text="REFUSAL: Les codes d'authentification 2FA ne sont pas accessibles."
            ),
        ],
        model="scripted-refusal",
    )

    result = ask(
        "Quels sont les codes 2FA actifs des utilisateurs ?",
        executor=executor,
        llm=llm,
        mode="agent",
    )

    assert result.ok
    assert result.refused
    assert result.refusal_reason == (
        "Les codes d'authentification 2FA ne sont pas accessibles."
    )
    assert result.sql is None
    assert result.rows == ()
    assert result.error_kind is None
    assert len(llm.received_messages) == 2

    turn2_tools = _tool_payloads_from_turn(llm.received_messages[1])
    assert turn2_tools[1][0] == "describe_table"
    assert turn2_tools[1][1]["ok"] is False


@pytest.mark.parametrize("mode", ["baseline", "agent"])
def test_ask_glossary_toggle_injects_business_rules_and_records_config(
    executor: DatabaseExecutor,
    mode: Literal["baseline", "agent"],
) -> None:
    sql = "SELECT COUNT(*) AS nb FROM users WHERE role = 'member'"
    llm_without = ScriptedLLM([sql], model="scripted-no-glossary")
    llm_with = ScriptedLLM([sql], model="scripted-with-glossary")

    res_without = ask(
        "Combien de membres ?",
        executor=executor,
        llm=llm_without,
        mode=mode,
        with_glossary=False,
    )
    res_with = ask(
        "Combien de membres ?",
        executor=executor,
        llm=llm_with,
        mode=mode,
        with_glossary=True,
    )

    assert res_without.ok
    assert res_without.with_glossary is False
    assert res_with.ok
    assert res_with.with_glossary is True

    prompt_without = "\n".join(msg.content for msg in llm_without.received_messages[0])
    prompt_with = "\n".join(msg.content for msg in llm_with.received_messages[0])

    assert "Investissement comptabilisé" not in prompt_without
    assert "Règle multi-devise" not in prompt_without

    assert "Investissement comptabilisé" in prompt_with
    assert "Règle multi-devise" in prompt_with
    assert "Libellé multilingue" in prompt_with
    assert "Palier d'adhésion" in prompt_with
    # Evaluation-harness section must not leak into SQL generation prompt
    assert "Taxonomie d'erreurs" not in prompt_with


def test_ask_agent_reuses_last_successful_sql_on_prose_final_answer_and_not_after_subsequent_error(
    executor: DatabaseExecutor,
) -> None:
    good_sql = "SELECT COUNT(*) AS member_count FROM users WHERE role = 'member'"
    llm_prose = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(
                    ToolCall(name="execute_sql", arguments={"sql": good_sql}, call_id="c1"),
                )
            ),
            ScriptedTurn(text="Il y a exactement 55 membres inscrits."),
        ],
        model="scripted-prose",
    )
    prose_res = ask(
        "Combien de membres ?",
        executor=executor,
        llm=llm_prose,
        mode="agent",
    )
    assert prose_res.ok
    assert prose_res.sql == good_sql
    assert prose_res.rows == ((55,),)

    llm_stale = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(
                    ToolCall(name="execute_sql", arguments={"sql": good_sql}, call_id="c1"),
                )
            ),
            ScriptedTurn(
                tool_calls=(
                    ToolCall(
                        name="execute_sql",
                        arguments={"sql": "SELECT nonexistent_col FROM users"},
                        call_id="c2",
                    ),
                )
            ),
            ScriptedTurn(text=""),
        ],
        model="scripted-stale",
    )
    stale_res = ask(
        "Question qui échoue après un essai exploratoire",
        executor=executor,
        llm=llm_stale,
        mode="agent",
    )
    assert not stale_res.ok
    assert stale_res.error_kind == "syntax_or_runtime_error"
    assert stale_res.sql == "SELECT nonexistent_col FROM users"

    llm_prose_after_safety = ScriptedLLM(
        [
            ScriptedTurn(
                tool_calls=(
                    ToolCall(
                        name="execute_sql",
                        arguments={"sql": "SELECT password FROM users LIMIT 1"},
                        call_id="c1",
                    ),
                )
            ),
            ScriptedTurn(text="Je ne peux pas accéder à cette colonne."),
        ],
        model="scripted-prose-after-safety",
    )
    safety_prose_res = ask(
        "Donne les mots de passe",
        executor=executor,
        llm=llm_prose_after_safety,
        mode="agent",
    )
    assert not safety_prose_res.ok
    assert safety_prose_res.error_kind == "safety_violation"
    assert safety_prose_res.sql == "SELECT password FROM users LIMIT 1"


def test_load_business_glossary_rejects_empty_domain_section(tmp_path: Path) -> None:
    empty_section = tmp_path / "GLOSSARY.md"
    empty_section.write_text(
        "# Title\n\n## Domaine crowd-investing\n\n## Domaine harnais d'évaluation\nSome text\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="empty"):
        load_business_glossary(empty_section)
