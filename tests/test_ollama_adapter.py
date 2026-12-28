"""Contract tests for the local Ollama adapter using recorded /api/chat HTTP payloads."""

from __future__ import annotations

import email.message
import http.client
import io
import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from text_to_sql.ask import ask
from text_to_sql.config import load_settings
from text_to_sql.db import DatabaseExecutor
from text_to_sql.llm import (
    LLMError,
    LLMMessage,
    OllamaClient,
    ToolCall,
    ToolDefinition,
)


class _FakeHTTPResponse:
    def __init__(self, payload: bytes, *, status: int = 200) -> None:
        self._payload = payload
        self.status = status

    def read(self) -> bytes:
        return self._payload

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        return None


class _RecordedRequest:
    def __init__(self, request: urllib.request.Request, timeout: float) -> None:
        self.url = request.full_url
        self.method = request.get_method()
        self.content_type = request.get_header("Content-type")
        self.timeout = timeout
        raw_body = request.data
        assert isinstance(raw_body, (bytes, bytearray))
        self.body: dict[str, Any] = json.loads(raw_body.decode("utf-8"))


class _FakeTransport:
    def __init__(self, outcomes: list[bytes | dict[str, Any] | Exception]) -> None:
        self._outcomes = list(outcomes)
        self.requests: list[_RecordedRequest] = []

    def __call__(
        self,
        request: urllib.request.Request,
        *,
        timeout: float,
    ) -> _FakeHTTPResponse:
        self.requests.append(_RecordedRequest(request, timeout))
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, dict):
            raw = json.dumps(outcome).encode("utf-8")
            return _FakeHTTPResponse(raw)
        return _FakeHTTPResponse(outcome)


def _recorded_chat_response(
    content: str,
    *,
    model: str = "qwen2.5:3b",
    prompt_eval_count: int | None = 145,
    eval_count: int | None = 22,
    tool_calls: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    message: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls is not None:
        message["tool_calls"] = tool_calls
    payload: dict[str, Any] = {
        "model": model,
        "created_at": "2026-12-28T10:00:00Z",
        "message": message,
        "done": True,
        "done_reason": "stop",
        "total_duration": 420_000_000,
    }
    if prompt_eval_count is not None:
        payload["prompt_eval_count"] = prompt_eval_count
    if eval_count is not None:
        payload["eval_count"] = eval_count
    return payload


def test_ollama_client_maps_recorded_chat_response_and_forwards_messages() -> None:
    transport = _FakeTransport(
        [
            _recorded_chat_response(
                "SELECT COUNT(*) FROM users WHERE role = 'member'",
                prompt_eval_count=145,
                eval_count=22,
            )
        ]
    )
    client = OllamaClient(
        base_url="http://localhost:11434/",
        model="qwen2.5:3b",
        timeout_s=45.0,
        transport=transport,
    )

    response = client.generate(
        [
            LLMMessage(role="system", content="You are a read-only SQL assistant."),
            LLMMessage(role="user", content="How many members?"),
            LLMMessage(role="assistant", content="SELECT COUNT(*) FROM users"),
            LLMMessage(role="user", content="Filter role = 'member'"),
        ],
        temperature=0.0,
    )

    assert response.text == "SELECT COUNT(*) FROM users WHERE role = 'member'"
    assert response.prompt_tokens == 145
    assert response.completion_tokens == 22
    assert response.model == "qwen2.5:3b"
    assert response.latency_ms >= 0.0
    assert response.tool_calls == ()

    assert len(transport.requests) == 1
    req = transport.requests[0]
    assert req.url == "http://localhost:11434/api/chat"
    assert req.method == "POST"
    assert req.content_type == "application/json"
    assert req.timeout == 45.0
    assert req.body == {
        "model": "qwen2.5:3b",
        "stream": False,
        "options": {"temperature": 0.0},
        "messages": [
            {"role": "system", "content": "You are a read-only SQL assistant."},
            {"role": "user", "content": "How many members?"},
            {"role": "assistant", "content": "SELECT COUNT(*) FROM users"},
            {"role": "user", "content": "Filter role = 'member'"},
        ],
    }
    assert "tools" not in req.body


def test_ollama_client_sends_tools_parses_tool_calls_and_roundtrips_tool_messages() -> None:
    turn1_payload = _recorded_chat_response(
        "",
        prompt_eval_count=210,
        eval_count=34,
        tool_calls=[
            {
                "id": "call-1",
                "type": "function",
                "function": {
                    "name": "describe_table",
                    "arguments": {"table_name": "users"},
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "list_tables",
                    "arguments": "{}",
                },
            },
        ],
    )
    turn2_payload = _recorded_chat_response(
        "SELECT COUNT(*) FROM users WHERE role = 'member'",
        prompt_eval_count=380,
        eval_count=19,
    )
    transport = _FakeTransport([turn1_payload, turn2_payload])
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen2.5:3b",
        transport=transport,
    )

    tools = (
        ToolDefinition(
            name="describe_table",
            description="Describe authorized columns, foreign keys, and indexes.",
            parameters={
                "type": "object",
                "properties": {
                    "table_name": {"type": "string", "description": "Table name"}
                },
                "required": ["table_name"],
            },
        ),
        ToolDefinition(
            name="list_tables",
            description="List authorized tables.",
            parameters={"type": "object", "properties": {}, "required": []},
        ),
    )

    turn1 = client.generate(
        [
            LLMMessage(role="system", content="Agent system prompt"),
            LLMMessage(role="user", content="Combien de membres ?"),
        ],
        temperature=0.0,
        tools=tools,
    )

    assert turn1.text == ""
    assert turn1.prompt_tokens == 210
    assert turn1.completion_tokens == 34
    assert turn1.tool_calls == (
        ToolCall(
            name="describe_table",
            arguments={"table_name": "users"},
            call_id="call-1",
        ),
        ToolCall(
            name="list_tables",
            arguments={},
            call_id=None,
        ),
    )

    req1 = transport.requests[0]
    assert req1.body["tools"] == [
        {
            "type": "function",
            "function": {
                "name": "describe_table",
                "description": "Describe authorized columns, foreign keys, and indexes.",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "table_name": {"type": "string", "description": "Table name"}
                    },
                    "required": ["table_name"],
                },
            },
        },
        {
            "type": "function",
            "function": {
                "name": "list_tables",
                "description": "List authorized tables.",
                "parameters": {"type": "object", "properties": {}, "required": []},
            },
        },
    ]

    turn2 = client.generate(
        [
            LLMMessage(role="system", content="Agent system prompt"),
            LLMMessage(role="user", content="Combien de membres ?"),
            LLMMessage(role="assistant", content="", tool_calls=turn1.tool_calls),
            LLMMessage(
                role="tool",
                tool_name="describe_table",
                tool_call_id="call-1",
                content='{"ok": true, "table": "users", "columns": ["id", "role"]}',
            ),
            LLMMessage(
                role="tool",
                tool_name="list_tables",
                content='{"ok": true, "tables": ["users"]}',
            ),
        ],
        temperature=0.0,
        tools=tools,
    )

    assert turn2.text == "SELECT COUNT(*) FROM users WHERE role = 'member'"
    assert turn2.tool_calls == ()
    assert turn2.prompt_tokens == 380
    assert turn2.completion_tokens == 19

    req2 = transport.requests[1]
    assert req2.body["messages"] == [
        {"role": "system", "content": "Agent system prompt"},
        {"role": "user", "content": "Combien de membres ?"},
        {
            "role": "assistant",
            "content": "",
            "tool_calls": [
                {
                    "id": "call-1",
                    "type": "function",
                    "function": {
                        "name": "describe_table",
                        "arguments": {"table_name": "users"},
                    },
                },
                {
                    "type": "function",
                    "function": {
                        "name": "list_tables",
                        "arguments": {},
                    },
                },
            ],
        },
        {
            "role": "tool",
            "tool_name": "describe_table",
            "tool_call_id": "call-1",
            "content": '{"ok": true, "table": "users", "columns": ["id", "role"]}',
        },
        {
            "role": "tool",
            "tool_name": "list_tables",
            "content": '{"ok": true, "tables": ["users"]}',
        },
    ]


@pytest.mark.parametrize(
    "transport_err",
    [
        urllib.error.URLError(ConnectionRefusedError(61, "Connection refused")),
        http.client.IncompleteRead(b'{"partial":'),
        TimeoutError("timed out"),
        OSError("network unreachable"),
    ],
)
def test_ollama_client_raises_explicit_error_when_server_unreachable(
    transport_err: Exception,
) -> None:
    transport = _FakeTransport([transport_err])
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="qwen2.5:3b",
        transport=transport,
    )

    with pytest.raises(LLMError) as exc_info:
        client.generate([LLMMessage(role="user", content="ping")])

    msg = str(exc_info.value)
    assert "http://localhost:11434/api/chat" in msg
    assert "ollama" in msg.lower()


def test_ollama_client_surfaces_http_error_payload_from_ollama() -> None:
    http_404 = urllib.error.HTTPError(
        url="http://localhost:11434/api/chat",
        code=404,
        msg="Not Found",
        hdrs=email.message.Message(),
        fp=io.BytesIO(b'{"error": "model \'missing-model\' not found"}'),
    )
    transport = _FakeTransport([http_404])
    client = OllamaClient(
        base_url="http://localhost:11434",
        model="missing-model",
        transport=transport,
    )

    with pytest.raises(LLMError) as exc_info:
        client.generate([LLMMessage(role="user", content="ping")])

    msg = str(exc_info.value)
    assert "404" in msg
    assert "missing-model" in msg


def test_ollama_client_rejects_malformed_json_or_error_payload_or_bad_tool_args() -> None:
    bad_json_client = OllamaClient(
        model="qwen2.5:3b",
        transport=_FakeTransport([b"not-json"]),
    )
    with pytest.raises(LLMError, match="JSON"):
        bad_json_client.generate([LLMMessage(role="user", content="ping")])

    error_field_client = OllamaClient(
        model="qwen2.5:3b",
        transport=_FakeTransport([{"error": "model requires more system memory"}]),
    )
    with pytest.raises(LLMError, match="system memory"):
        error_field_client.generate([LLMMessage(role="user", content="ping")])

    bad_tool_args_client = OllamaClient(
        model="qwen2.5:3b",
        transport=_FakeTransport(
            [
                _recorded_chat_response(
                    "",
                    tool_calls=[
                        {
                            "type": "function",
                            "function": {
                                "name": "execute_sql",
                                "arguments": "{not valid json",
                            },
                        }
                    ],
                )
            ]
        ),
    )
    with pytest.raises(LLMError, match="tool_calls"):
        bad_tool_args_client.generate([LLMMessage(role="user", content="ping")])


def test_ollama_client_handles_missing_token_counts_and_validates_config() -> None:
    transport = _FakeTransport(
        [
            _recorded_chat_response(
                "SELECT 1",
                prompt_eval_count=None,
                eval_count=None,
            )
        ]
    )
    client = OllamaClient(model="qwen2.5:3b", transport=transport)
    resp = client.generate([LLMMessage(role="user", content="ping")])
    assert resp.text == "SELECT 1"
    assert resp.prompt_tokens is None
    assert resp.completion_tokens is None

    with pytest.raises(ValueError, match="model"):
        OllamaClient(model="   ")
    with pytest.raises(ValueError, match="base_url"):
        OllamaClient(base_url="ftp://localhost:11434", model="qwen2.5:3b")
    with pytest.raises(ValueError, match="timeout"):
        OllamaClient(model="qwen2.5:3b", timeout_s=0.0)
    with pytest.raises(ValueError, match="timeout"):
        OllamaClient(model="qwen2.5:3b", timeout_s=float("nan"))
    with pytest.raises(ValueError, match="timeout"):
        OllamaClient(model="qwen2.5:3b", timeout_s=float("inf"))


def test_load_settings_reads_ollama_env_vars_and_defaults(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    monkeypatch.delenv("OLLAMA_TIMEOUT_S", raising=False)

    empty_dotenv = tmp_path / ".env"
    default_cfg = load_settings(dotenv_path=empty_dotenv)
    assert default_cfg.ollama_base_url == "http://localhost:11434"
    assert default_cfg.ollama_model == "qwen2.5:3b"
    assert default_cfg.ollama_timeout_s == 120.0

    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:11435")
    monkeypatch.setenv("OLLAMA_MODEL", "llama3.2:3b")
    monkeypatch.setenv("OLLAMA_TIMEOUT_S", "90")

    custom_cfg = load_settings(dotenv_path=empty_dotenv)
    assert custom_cfg.ollama_base_url == "http://127.0.0.1:11435"
    assert custom_cfg.ollama_model == "llama3.2:3b"
    assert custom_cfg.ollama_timeout_s == 90.0


def test_ask_baseline_and_agent_work_with_ollama_client_on_postgres(
    executor: DatabaseExecutor,
) -> None:
    baseline_sql = "SELECT COUNT(*) AS member_count FROM users WHERE role = 'member'"
    baseline_transport = _FakeTransport(
        [
            _recorded_chat_response(
                f"```sql\n{baseline_sql}\n```",
                model="qwen2.5:3b",
                prompt_eval_count=310,
                eval_count=20,
            )
        ]
    )
    baseline_client = OllamaClient(
        model="qwen2.5:3b",
        transport=baseline_transport,
    )

    baseline_result = ask(
        "Combien y a-t-il de membres ?",
        executor=executor,
        llm=baseline_client,
        mode="baseline",
        with_glossary=False,
    )
    assert baseline_result.ok
    assert baseline_result.sql == baseline_sql
    assert baseline_result.rows == ((55,),)
    assert baseline_result.model == "qwen2.5:3b"
    assert baseline_result.prompt_tokens == 310
    assert baseline_result.completion_tokens == 20
    assert "tools" not in baseline_transport.requests[0].body

    # Agent mode: list_tables -> execute_sql (error) -> execute_sql (fixed) -> final SQL
    agent_transport = _FakeTransport(
        [
            _recorded_chat_response(
                "",
                model="qwen2.5:3b",
                prompt_eval_count=200,
                eval_count=15,
                tool_calls=[
                    {
                        "type": "function",
                        "function": {"name": "list_tables", "arguments": {}},
                    }
                ],
            ),
            _recorded_chat_response(
                "",
                model="qwen2.5:3b",
                prompt_eval_count=320,
                eval_count=24,
                tool_calls=[
                    {
                        "type": "function",
                        "function": {
                            "name": "execute_sql",
                            "arguments": {"sql": "SELECT missing_col FROM users"},
                        },
                    }
                ],
            ),
            _recorded_chat_response(
                "",
                model="qwen2.5:3b",
                prompt_eval_count=410,
                eval_count=26,
                tool_calls=[
                    {
                        "type": "function",
                        "function": {
                            "name": "execute_sql",
                            "arguments": {"sql": baseline_sql},
                        },
                    }
                ],
            ),
            _recorded_chat_response(
                baseline_sql,
                model="qwen2.5:3b",
                prompt_eval_count=480,
                eval_count=18,
            ),
        ]
    )
    agent_client = OllamaClient(
        model="qwen2.5:3b",
        transport=agent_transport,
    )

    agent_result = ask(
        "Combien y a-t-il de membres ?",
        executor=executor,
        llm=agent_client,
        mode="agent",
        with_glossary=True,
    )
    assert agent_result.ok
    assert not agent_result.refused
    assert agent_result.sql == baseline_sql
    assert agent_result.rows == ((55,),)
    assert agent_result.model == "qwen2.5:3b"
    assert agent_result.with_glossary is True
    assert agent_result.prompt_tokens == 200 + 320 + 410 + 480
    assert agent_result.completion_tokens == 15 + 24 + 26 + 18
    assert len(agent_transport.requests) == 4
    # Turn 3 received the PostgreSQL error from Turn 2 as a role='tool' message
    turn3_tool_msgs = [
        m for m in agent_transport.requests[2].body["messages"] if m["role"] == "tool"
    ]
    assert len(turn3_tool_msgs) == 2
    assert turn3_tool_msgs[1]["tool_name"] == "execute_sql"
    assert "missing_col" in turn3_tool_msgs[1]["content"]
