"""LLM provider interface and Google Gemini adapter."""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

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
class LLMMessage:
    role: Literal["system", "user", "assistant"]
    content: str


@dataclass(frozen=True)
class LLMResponse:
    text: str
    prompt_tokens: int | None
    completion_tokens: int | None
    latency_ms: float
    model: str


class LLMError(RuntimeError):
    """Base error raised by LLM adapters."""


class LLMRateLimitError(LLMError):
    """Raised when an LLM provider keeps returning 429 after all retries."""


class LLMClient(Protocol):
    """Minimal provider-agnostic interface for text generation."""

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        temperature: float = 0.0,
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
    ) -> LLMResponse:
        system_parts = [msg.content for msg in messages if msg.role == "system"]
        system_instruction = "\n\n".join(system_parts) if system_parts else None

        contents: list[genai_types.Content] = []
        for msg in messages:
            if msg.role == "system":
                continue
            role = "model" if msg.role == "assistant" else "user"
            contents.append(
                genai_types.Content(
                    role=role,
                    parts=[genai_types.Part.from_text(text=msg.content)],
                )
            )

        config = genai_types.GenerateContentConfig(
            system_instruction=system_instruction,
            temperature=temperature,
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

        return LLMResponse(
            text=response.text or "",
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=elapsed_ms,
            model=self._model,
        )
