"""LLM provider interface and Google Gemini adapter."""

from __future__ import annotations

import json
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from text_to_sql.config import DEFAULT_GEMINI_MODEL

_TRANSPORT_EXCEPTIONS: list[type[Exception]] = [OSError, TimeoutError]
try:
    import httpx2

    _TRANSPORT_EXCEPTIONS.append(httpx2.HTTPError)
except ImportError:
    pass
try:
    import httpx  # type: ignore[import-not-found]

    _TRANSPORT_EXCEPTIONS.append(httpx.HTTPError)
except ImportError:
    pass
_TRANSPORT_EXCEPTION_TUPLE: tuple[type[Exception], ...] = tuple(_TRANSPORT_EXCEPTIONS)


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    name: str
    arguments: dict[str, Any]
    call_id: str | None = None
    provider_signature: bytes | None = None


@dataclass(frozen=True)
class LLMMessage:
    role: Literal["system", "user", "assistant", "tool"]
    content: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    tool_name: str | None = None
    tool_call_id: str | None = None

    def __post_init__(self) -> None:
        if self.role == "tool" and not self.tool_name:
            raise ValueError("LLMMessage with role='tool' requires a non-empty tool_name.")
        if self.role != "assistant" and self.tool_calls:
            raise ValueError("Only assistant LLMMessage instances may carry tool_calls.")


@dataclass(frozen=True)
class LLMResponse:
    text: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: float
    model: str
    tool_calls: tuple[ToolCall, ...] = ()


class LLMError(RuntimeError):
    """Base error raised by LLM adapters."""


class LLMRateLimitError(LLMError):
    """Raised when an LLM provider keeps returning 429 after all retries."""


class LLMClient(Protocol):
    """Minimal provider-agnostic interface for text generation and tool calling."""

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        temperature: float = 0.0,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> LLMResponse: ...


class _GenAIModelsProtocol(Protocol):
    def generate_content(
        self,
        *,
        model: str,
        contents: list[genai_types.Content],
        config: genai_types.GenerateContentConfig,
    ) -> genai_types.GenerateContentResponse: ...


class _GenAIClientProtocol(Protocol):
    @property
    def models(self) -> _GenAIModelsProtocol: ...


def _is_rate_limit(exc: genai_errors.APIError) -> bool:
    return exc.code == 429 or "RESOURCE_EXHAUSTED" in str(exc)


def _parse_tool_response_payload(raw_content: str) -> dict[str, Any]:
    try:
        parsed = json.loads(raw_content)
    except json.JSONDecodeError:
        return {"output": raw_content}
    if isinstance(parsed, dict):
        return parsed
    return {"result": parsed}


def _to_genai_contents(messages: Sequence[LLMMessage]) -> list[genai_types.Content]:
    contents: list[genai_types.Content] = []
    pending_tool_parts: list[genai_types.Part] = []

    def _flush_tool_parts() -> None:
        if pending_tool_parts:
            contents.append(
                genai_types.Content(role="user", parts=list(pending_tool_parts))
            )
            pending_tool_parts.clear()

    for msg in messages:
        if msg.role == "system":
            continue
        if msg.role == "tool":
            assert msg.tool_name is not None
            pending_tool_parts.append(
                genai_types.Part.from_function_response(
                    name=msg.tool_name,
                    response=_parse_tool_response_payload(msg.content),
                    id=msg.tool_call_id,
                )
            )
            continue

        _flush_tool_parts()

        if msg.role == "assistant":
            parts: list[genai_types.Part] = []
            if msg.content:
                parts.append(genai_types.Part.from_text(text=msg.content))
            for tc in msg.tool_calls:
                parts.append(
                    genai_types.Part(
                        function_call=genai_types.FunctionCall(
                            id=tc.call_id,
                            name=tc.name,
                            args=dict(tc.arguments),
                        ),
                        thought_signature=tc.provider_signature,
                    )
                )
            if not parts:
                parts.append(genai_types.Part.from_text(text=""))
            contents.append(genai_types.Content(role="model", parts=parts))
        else:
            contents.append(
                genai_types.Content(
                    role="user",
                    parts=[genai_types.Part.from_text(text=msg.content)],
                )
            )

    _flush_tool_parts()
    return contents


def _extract_genai_parts(
    response: genai_types.GenerateContentResponse,
) -> tuple[str, tuple[ToolCall, ...]]:
    text_parts: list[str] = []
    tool_calls: list[ToolCall] = []

    candidates = response.candidates or []
    if candidates:
        content = candidates[0].content
        parts = content.parts if content is not None and content.parts else []
        for part in parts:
            if part.text and not part.thought:
                text_parts.append(part.text)
            if part.function_call is not None and part.function_call.name:
                tool_calls.append(
                    ToolCall(
                        name=part.function_call.name,
                        arguments=dict(part.function_call.args or {}),
                        call_id=part.function_call.id,
                        provider_signature=part.thought_signature,
                    )
                )

    return "".join(text_parts), tuple(tool_calls)


class GeminiClient:
    """Google Gemini API adapter using the official google-genai SDK."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = DEFAULT_GEMINI_MODEL,
        sdk_client: _GenAIClientProtocol | None = None,
        max_retries: int = 3,
        base_delay_s: float = 1.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        if sdk_client is None:
            if not api_key:
                raise ValueError(
                    "GEMINI_API_KEY is required to initialize GeminiClient."
                )
            client: _GenAIClientProtocol = genai.Client(api_key=api_key)
        else:
            client = sdk_client
        self._client = client
        self._model = model
        self._max_retries = max_retries
        self._base_delay_s = base_delay_s
        self._sleep = sleep_fn

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        temperature: float = 0.0,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> LLMResponse:
        system_parts = [msg.content for msg in messages if msg.role == "system"]
        system_instruction = "\n\n".join(system_parts) if system_parts else None
        contents = _to_genai_contents(messages)

        genai_tools: genai_types.ToolListUnion | None = None
        afc_config: genai_types.AutomaticFunctionCallingConfig | None = None
        if tools:
            declarations = [
                genai_types.FunctionDeclaration(
                    name=tool.name,
                    description=tool.description,
                    parameters_json_schema=tool.parameters,
                )
                for tool in tools
            ]
            genai_tools = [genai_types.Tool(function_declarations=declarations)]
            afc_config = genai_types.AutomaticFunctionCallingConfig(disable=True)

        config = genai_types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
            tools=genai_tools,
            automatic_function_calling=afc_config,
        )

        started = time.perf_counter()
        attempt = 0
        while True:
            try:
                response = self._client.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=config,
                )
                break
            except genai_errors.APIError as exc:
                if _is_rate_limit(exc):
                    if attempt >= self._max_retries:
                        raise LLMRateLimitError(
                            f"Gemini API rate-limited after {self._max_retries} retries: {exc}"
                        ) from exc
                    delay = self._base_delay_s * (2**attempt)
                    self._sleep(delay)
                    attempt += 1
                    continue
                raise LLMError(f"Gemini API error ({exc.code}): {exc}") from exc
            except _TRANSPORT_EXCEPTION_TUPLE as exc:
                raise LLMError(f"Gemini network error: {exc}") from exc

        elapsed_ms = (time.perf_counter() - started) * 1000.0
        usage = response.usage_metadata
        prompt_tokens = usage.prompt_token_count if usage is not None else None
        completion_tokens = usage.candidates_token_count if usage is not None else None
        text, tool_calls = _extract_genai_parts(response)

        return LLMResponse(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=elapsed_ms,
            model=self._model,
            tool_calls=tool_calls,
        )
