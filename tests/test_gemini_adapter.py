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
