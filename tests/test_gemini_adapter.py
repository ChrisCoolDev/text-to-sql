"""Contract tests for the Google Gemini adapter using real google-genai response/error types."""

from __future__ import annotations

import httpx2
import pytest
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from text_to_sql.llm import (
    GeminiClient,
    LLMError,
    LLMMessage,
    LLMRateLimitError,
    ToolCall,
    ToolDefinition,
)


def _recorded_response(
    text: str,
    *,
    prompt_tokens: int = 140,
    candidates_tokens: int = 18,
) -> genai_types.GenerateContentResponse:
    return genai_types.GenerateContentResponse(
        candidates=[
            genai_types.Candidate(
                content=genai_types.Content(
                    role="model",
                    parts=[genai_types.Part.from_text(text=text)],
                )
            )
        ],
        usage_metadata=genai_types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt_tokens,
            candidates_token_count=candidates_tokens,
            total_token_count=prompt_tokens + candidates_tokens,
        ),
    )


def _rate_limit_error() -> genai_errors.ClientError:
    return genai_errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Resource has been exhausted (e.g. check quota).",
                "status": "RESOURCE_EXHAUSTED",
            }
        },
    )


class _RecordedCall:
    def __init__(
        self,
        *,
        model: str,
        contents: list[genai_types.Content],
        config: genai_types.GenerateContentConfig,
    ) -> None:
        self.model = model
        self.contents = contents
        self.config = config


class _FakeModels:
    def __init__(
        self, outcomes: list[genai_types.GenerateContentResponse | Exception]
    ) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[_RecordedCall] = []

    def generate_content(
        self,
        *,
        model: str,
        contents: list[genai_types.Content],
        config: genai_types.GenerateContentConfig,
    ) -> genai_types.GenerateContentResponse:
        self.calls.append(_RecordedCall(model=model, contents=contents, config=config))
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _FakeSDKClient:
    def __init__(
        self, outcomes: list[genai_types.GenerateContentResponse | Exception]
    ) -> None:
        self._models = _FakeModels(outcomes)

    @property
    def models(self) -> _FakeModels:
        return self._models


def test_gemini_client_maps_recorded_response_and_forwards_messages_and_system() -> None:
    fake_sdk = _FakeSDKClient(
        [_recorded_response("SELECT COUNT(*) FROM users WHERE role = 'member'")]
    )
    client = GeminiClient(model="gemini-flash-latest", sdk_client=fake_sdk)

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
    assert response.prompt_tokens == 140
    assert response.completion_tokens == 18
    assert response.model == "gemini-flash-latest"
    assert response.latency_ms >= 0.0

    assert len(fake_sdk.models.calls) == 1
    call = fake_sdk.models.calls[0]
    assert call.model == "gemini-flash-latest"
    assert call.config.system_instruction == "You are a read-only SQL assistant."
    assert call.config.temperature == 0.0
    assert [(c.role, c.parts[0].text if c.parts else None) for c in call.contents] == [
        ("user", "How many members?"),
        ("model", "SELECT COUNT(*) FROM users"),
        ("user", "Filter role = 'member'"),
    ]


def test_gemini_client_retries_with_exponential_backoff_on_429() -> None:
    fake_sdk = _FakeSDKClient(
        [
            _rate_limit_error(),
            _rate_limit_error(),
            _recorded_response("SELECT 1"),
        ]
    )
    sleeps: list[float] = []
    client = GeminiClient(
        model="gemini-flash-latest",
        sdk_client=fake_sdk,
        max_retries=3,
        base_delay_s=1.0,
        sleep_fn=sleeps.append,
    )

    response = client.generate([LLMMessage(role="user", content="ping")])

    assert response.text == "SELECT 1"
    assert sleeps == [1.0, 2.0]
    assert len(fake_sdk.models.calls) == 3


def test_gemini_client_raises_rate_limit_error_when_429_retries_exhausted() -> None:
    fake_sdk = _FakeSDKClient(
        [_rate_limit_error(), _rate_limit_error(), _rate_limit_error()]
    )
    sleeps: list[float] = []
    client = GeminiClient(
        model="gemini-flash-latest",
        sdk_client=fake_sdk,
        max_retries=2,
        base_delay_s=0.5,
        sleep_fn=sleeps.append,
    )

    with pytest.raises(LLMRateLimitError):
        client.generate([LLMMessage(role="user", content="ping")])

    assert sleeps == [0.5, 1.0]
    assert len(fake_sdk.models.calls) == 3


def test_gemini_client_does_not_retry_non_429_api_errors() -> None:
    bad_request = genai_errors.ClientError(
        400,
        {
            "error": {
                "code": 400,
                "message": "Invalid argument",
                "status": "INVALID_ARGUMENT",
            }
        },
    )
    fake_sdk = _FakeSDKClient([bad_request])
    sleeps: list[float] = []
    client = GeminiClient(
        model="gemini-flash-latest",
        sdk_client=fake_sdk,
        max_retries=3,
        base_delay_s=1.0,
        sleep_fn=sleeps.append,
    )

    with pytest.raises(LLMError):
        client.generate([LLMMessage(role="user", content="ping")])

    assert sleeps == []
    assert len(fake_sdk.models.calls) == 1


@pytest.mark.parametrize(
    "transport_err",
    [
        httpx2.ConnectError("DNS lookup failed"),
        TimeoutError("timed out"),
    ],
)
def test_gemini_client_wraps_network_transport_errors_in_llm_error(
    transport_err: Exception,
) -> None:
    fake_sdk = _FakeSDKClient([transport_err])
    client = GeminiClient(model="gemini-flash-latest", sdk_client=fake_sdk)

    with pytest.raises(LLMError, match="network error"):
        client.generate([LLMMessage(role="user", content="ping")])


def test_gemini_client_requires_api_key_when_no_sdk_client_provided() -> None:
    with pytest.raises(ValueError, match="GEMINI_API_KEY"):
        GeminiClient(api_key=None, model="gemini-flash-latest")


def test_gemini_client_sends_tools_parses_function_calls_and_roundtrips_tool_responses() -> None:
    fc_part_1 = genai_types.Part(
        function_call=genai_types.FunctionCall(
            id="call-1",
            name="describe_table",
            args={"table_name": "users"},
        ),
        thought_signature=b"sig-123",
    )
    fc_part_2 = genai_types.Part(
        function_call=genai_types.FunctionCall(
            id="call-2",
            name="list_tables",
            args={},
        ),
    )
    tool_call_response = genai_types.GenerateContentResponse(
        candidates=[
            genai_types.Candidate(
                content=genai_types.Content(role="model", parts=[fc_part_1, fc_part_2])
            )
        ],
        usage_metadata=genai_types.GenerateContentResponseUsageMetadata(
            prompt_token_count=200,
            candidates_token_count=15,
            total_token_count=215,
        ),
    )
    final_response = _recorded_response("SELECT COUNT(*) FROM users WHERE role = 'member'")

    fake_sdk = _FakeSDKClient([tool_call_response, final_response])
    client = GeminiClient(model="gemini-3.5-flash-lite", sdk_client=fake_sdk)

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
    assert turn1.tool_calls == (
        ToolCall(
            name="describe_table",
            arguments={"table_name": "users"},
            call_id="call-1",
            provider_signature=b"sig-123",
        ),
        ToolCall(
            name="list_tables",
            arguments={},
            call_id="call-2",
            provider_signature=None,
        ),
    )
    assert turn1.prompt_tokens == 200
    assert turn1.completion_tokens == 15

    call1 = fake_sdk.models.calls[0]
    assert call1.config.tools is not None
    assert len(call1.config.tools) == 1
    first_tool = call1.config.tools[0]
    assert isinstance(first_tool, genai_types.Tool)
    assert first_tool.function_declarations is not None
    assert [fd.name for fd in first_tool.function_declarations] == [
        "describe_table",
        "list_tables",
    ]
    assert call1.config.automatic_function_calling is not None
    assert call1.config.automatic_function_calling.disable is True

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
                tool_call_id="call-2",
                content='{"ok": true, "tables": ["users"]}',
            ),
        ],
        temperature=0.0,
        tools=tools,
    )

    assert turn2.text == "SELECT COUNT(*) FROM users WHERE role = 'member'"
    assert turn2.tool_calls == ()

    call2 = fake_sdk.models.calls[1]
    assert [c.role for c in call2.contents] == ["user", "model", "user"]
    model_parts = call2.contents[1].parts
    assert model_parts is not None and len(model_parts) == 2
    assert model_parts[0].function_call is not None
    assert model_parts[0].function_call.name == "describe_table"
    assert model_parts[0].thought_signature == b"sig-123"
    assert model_parts[1].function_call is not None
    assert model_parts[1].function_call.name == "list_tables"

    tool_resp_parts = call2.contents[2].parts
    assert tool_resp_parts is not None and len(tool_resp_parts) == 2
    assert tool_resp_parts[0].function_response is not None
    assert tool_resp_parts[0].function_response.name == "describe_table"
    assert tool_resp_parts[0].function_response.response == {
        "ok": True,
        "table": "users",
        "columns": ["id", "role"],
    }
    assert tool_resp_parts[1].function_response is not None
    assert tool_resp_parts[1].function_response.name == "list_tables"


def test_gemini_client_honors_server_retry_delay_on_429() -> None:
    rate_limit_with_hint = genai_errors.ClientError(
        429,
        {
            "error": {
                "code": 429,
                "message": "Quota exceeded. Please retry in 12.5s.",
                "status": "RESOURCE_EXHAUSTED",
                "details": [{"retryDelay": "12s"}],
            }
        },
    )
    fake_sdk = _FakeSDKClient(
        [rate_limit_with_hint, _recorded_response("SELECT 1")]
    )
    sleeps: list[float] = []
    client = GeminiClient(
        model="gemini-3.5-flash-lite",
        sdk_client=fake_sdk,
        max_retries=3,
        base_delay_s=1.0,
        sleep_fn=sleeps.append,
    )

    response = client.generate([LLMMessage(role="user", content="ping")])

    assert response.text == "SELECT 1"
    assert len(sleeps) == 1
    assert sleeps[0] >= 12.5
    assert sleeps[0] <= 14.0


def test_gemini_client_default_backoff_covers_one_minute_rpm_window() -> None:
    fake_sdk = _FakeSDKClient(
        [_rate_limit_error() for _ in range(5)] + [_recorded_response("SELECT 1")]
    )
    sleeps: list[float] = []
    client = GeminiClient(
        model="gemini-3.5-flash-lite",
        sdk_client=fake_sdk,
        sleep_fn=sleeps.append,
    )

    response = client.generate([LLMMessage(role="user", content="ping")])

    assert response.text == "SELECT 1"
    assert len(sleeps) == 5
    assert sum(sleeps) >= 60.0


def test_gemini_client_retries_transient_503_unavailable_errors() -> None:
    unavailable = genai_errors.ServerError(
        503,
        {
            "error": {
                "code": 503,
                "message": "This model is currently experiencing high demand.",
                "status": "UNAVAILABLE",
            }
        },
    )
    fake_sdk = _FakeSDKClient([unavailable, _recorded_response("SELECT 1")])
    sleeps: list[float] = []
    client = GeminiClient(
        model="gemini-3.5-flash-lite",
        sdk_client=fake_sdk,
        max_retries=3,
        base_delay_s=1.0,
        sleep_fn=sleeps.append,
    )

    response = client.generate([LLMMessage(role="user", content="ping")])

    assert response.text == "SELECT 1"
    assert sleeps == [1.0]
    assert len(fake_sdk.models.calls) == 2


def test_gemini_client_retries_transient_remote_protocol_disconnect() -> None:
    disconnect = httpx2.RemoteProtocolError("Server disconnected without sending a response.")
    fake_sdk = _FakeSDKClient([disconnect, _recorded_response("SELECT 1")])
    sleeps: list[float] = []
    client = GeminiClient(
        model="gemini-3.5-flash-lite",
        sdk_client=fake_sdk,
        max_retries=3,
        base_delay_s=1.0,
        sleep_fn=sleeps.append,
    )

    response = client.generate([LLMMessage(role="user", content="ping")])

    assert response.text == "SELECT 1"
    assert sleeps == [1.0]
    assert len(fake_sdk.models.calls) == 2
