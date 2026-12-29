"""LLM provider interface and adapters (Google Gemini and local Ollama)."""

from __future__ import annotations

import http.client
import json
import math
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Literal, Protocol, cast, get_args

from google import genai
from google.genai import errors as genai_errors
from google.genai import types as genai_types

from text_to_sql.config import (
    DEFAULT_GEMINI_MODEL,
    DEFAULT_OLLAMA_BASE_URL,
    DEFAULT_OLLAMA_MODEL,
    DEFAULT_OLLAMA_TIMEOUT_S,
    Settings,
)

LLMProvider = Literal["gemini", "ollama"]
SUPPORTED_PROVIDERS: tuple[LLMProvider, ...] = get_args(LLMProvider)

_TRANSPORT_EXCEPTIONS: list[type[Exception]] = [OSError, TimeoutError]
_RETRYABLE_TRANSPORT_EXCEPTIONS: list[type[Exception]] = []
try:
    import httpx2

    _TRANSPORT_EXCEPTIONS.append(httpx2.HTTPError)
    _RETRYABLE_TRANSPORT_EXCEPTIONS.append(httpx2.RemoteProtocolError)
except ImportError:
    pass
try:
    import httpx  # type: ignore[import-not-found]

    _TRANSPORT_EXCEPTIONS.append(httpx.HTTPError)
    _RETRYABLE_TRANSPORT_EXCEPTIONS.append(httpx.RemoteProtocolError)
except ImportError:
    pass
_TRANSPORT_EXCEPTION_TUPLE: tuple[type[Exception], ...] = tuple(_TRANSPORT_EXCEPTIONS)
_RETRYABLE_TRANSPORT_EXCEPTION_TUPLE: tuple[type[Exception], ...] = tuple(
    _RETRYABLE_TRANSPORT_EXCEPTIONS
)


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


_RETRY_IN_RE = re.compile(r"retry in\s+(\d+(?:\.\d+)?)s", re.IGNORECASE)
_RETRY_DELAY_RE = re.compile(r"retryDelay['\"]?\s*[:=]\s*['\"]?(\d+(?:\.\d+)?)s", re.IGNORECASE)
_MAX_RETRY_DELAY_S = 65.0


_TRANSIENT_HTTP_CODES: frozenset[int] = frozenset({500, 502, 503, 504})


def _is_rate_limit(exc: genai_errors.APIError) -> bool:
    return exc.code == 429 or "RESOURCE_EXHAUSTED" in str(exc)


def _is_transient_server_error(exc: genai_errors.APIError) -> bool:
    return exc.code in _TRANSIENT_HTTP_CODES or "UNAVAILABLE" in str(exc)


def _extract_retry_delay_s(exc: genai_errors.APIError) -> float | None:
    text = str(exc)
    delays: list[float] = []
    for pattern in (_RETRY_IN_RE, _RETRY_DELAY_RE):
        for match in pattern.finditer(text):
            value = float(match.group(1))
            if math.isfinite(value) and value > 0:
                delays.append(min(value, _MAX_RETRY_DELAY_S))
    if not delays:
        return None
    return max(delays) + 0.5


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
        max_retries: int = 5,
        base_delay_s: float = 2.0,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        cleaned_model = model.strip()
        if not cleaned_model:
            raise ValueError("Gemini model must not be empty.")
        if sdk_client is None:
            if not api_key:
                raise ValueError(
                    "GEMINI_API_KEY is required to initialize GeminiClient."
                )
            client: _GenAIClientProtocol = genai.Client(api_key=api_key)
        else:
            client = sdk_client
        self._client = client
        self._model = cleaned_model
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
                is_rl = _is_rate_limit(exc)
                if is_rl or _is_transient_server_error(exc):
                    if attempt >= self._max_retries:
                        if is_rl:
                            raise LLMRateLimitError(
                                f"Gemini API rate-limited after {self._max_retries} retries: {exc}"
                            ) from exc
                        raise LLMError(
                            f"Gemini API error ({exc.code}) after {self._max_retries} retries: {exc}"
                        ) from exc
                    exp_delay = self._base_delay_s * (2**attempt)
                    server_delay = _extract_retry_delay_s(exc)
                    delay = (
                        max(exp_delay, server_delay)
                        if server_delay is not None
                        else exp_delay
                    )
                    self._sleep(delay)
                    attempt += 1
                    continue
                raise LLMError(f"Gemini API error ({exc.code}): {exc}") from exc
            except _RETRYABLE_TRANSPORT_EXCEPTION_TUPLE as exc:
                if attempt >= self._max_retries:
                    raise LLMError(
                        f"Gemini network error after {self._max_retries} retries: {exc}"
                    ) from exc
                self._sleep(self._base_delay_s * (2**attempt))
                attempt += 1
                continue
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


class _HTTPResponseProtocol(Protocol):
    def read(self) -> bytes: ...
    def __enter__(self) -> _HTTPResponseProtocol: ...
    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None: ...


class _HTTPTransport(Protocol):
    def __call__(
        self,
        request: urllib.request.Request,
        *,
        timeout: float,
    ) -> _HTTPResponseProtocol: ...


_LOOPBACK_HOSTS: frozenset[str] = frozenset({"localhost", "127.0.0.1", "::1"})
_DIRECT_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _urlopen_direct_loopback(
    request: urllib.request.Request,
    *,
    timeout: float,
) -> _HTTPResponseProtocol:
    hostname = urllib.parse.urlparse(request.full_url).hostname
    if hostname in _LOOPBACK_HOSTS:
        return cast(_HTTPResponseProtocol, _DIRECT_OPENER.open(request, timeout=timeout))
    return cast(
        _HTTPResponseProtocol,
        urllib.request.urlopen(request, timeout=timeout),
    )


def _optional_int(value: Any) -> int | None:
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    return None


def _to_ollama_messages(messages: Sequence[LLMMessage]) -> list[dict[str, Any]]:
    serialized: list[dict[str, Any]] = []
    for msg in messages:
        if msg.role == "tool":
            assert msg.tool_name is not None
            tool_entry: dict[str, Any] = {
                "role": "tool",
                "tool_name": msg.tool_name,
                "content": msg.content,
            }
            if msg.tool_call_id is not None:
                tool_entry["tool_call_id"] = msg.tool_call_id
            serialized.append(tool_entry)
            continue

        entry: dict[str, Any] = {"role": msg.role, "content": msg.content}
        if msg.role == "assistant" and msg.tool_calls:
            raw_calls: list[dict[str, Any]] = []
            for tc in msg.tool_calls:
                call_obj: dict[str, Any] = {
                    "type": "function",
                    "function": {
                        "name": tc.name,
                        "arguments": dict(tc.arguments),
                    },
                }
                if tc.call_id is not None:
                    call_obj["id"] = tc.call_id
                raw_calls.append(call_obj)
            entry["tool_calls"] = raw_calls
        serialized.append(entry)
    return serialized


def _to_ollama_tools(tools: Sequence[ToolDefinition]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool.name,
                "description": tool.description,
                "parameters": tool.parameters,
            },
        }
        for tool in tools
    ]


def _parse_ollama_tool_calls(raw_calls: Any) -> tuple[ToolCall, ...]:
    if raw_calls is None:
        return ()
    if not isinstance(raw_calls, list):
        raise LLMError("Invalid Ollama /api/chat response: 'tool_calls' must be a list.")

    parsed: list[ToolCall] = []
    for item in raw_calls:
        if not isinstance(item, dict):
            raise LLMError(
                "Invalid Ollama /api/chat response: each entry in 'tool_calls' must be an object."
            )
        func = item.get("function")
        if not isinstance(func, dict):
            raise LLMError(
                "Invalid Ollama /api/chat response: 'tool_calls' entry missing 'function' object."
            )
        name = func.get("name")
        if not isinstance(name, str) or not name.strip():
            raise LLMError(
                "Invalid Ollama /api/chat response: 'tool_calls' entry missing function 'name'."
            )

        raw_args = func.get("arguments")
        if raw_args is None:
            arguments: dict[str, Any] = {}
        elif isinstance(raw_args, dict):
            arguments = dict(raw_args)
        elif isinstance(raw_args, str):
            try:
                decoded = json.loads(raw_args)
            except json.JSONDecodeError as exc:
                raise LLMError(
                    f"Invalid Ollama /api/chat response: malformed JSON in 'tool_calls' arguments for {name!r}: {exc}"
                ) from exc
            if not isinstance(decoded, dict):
                raise LLMError(
                    f"Invalid Ollama /api/chat response: 'tool_calls' arguments for {name!r} must decode to a JSON object."
                )
            arguments = decoded
        else:
            raise LLMError(
                f"Invalid Ollama /api/chat response: invalid 'tool_calls' arguments type for {name!r}."
            )

        raw_id = item.get("id")
        call_id = raw_id if isinstance(raw_id, str) and raw_id else None
        parsed.append(ToolCall(name=name, arguments=arguments, call_id=call_id))
    return tuple(parsed)


def _extract_ollama_http_error(exc: urllib.error.HTTPError) -> str:
    raw_body = ""
    try:
        raw_bytes = exc.read()
        raw_body = raw_bytes.decode("utf-8", errors="replace").strip()
    except (OSError, http.client.HTTPException):
        raw_body = ""
    finally:
        exc.close()

    if raw_body:
        try:
            payload = json.loads(raw_body)
        except json.JSONDecodeError:
            return raw_body
        if isinstance(payload, dict):
            error_msg = payload.get("error")
            if isinstance(error_msg, str) and error_msg:
                return error_msg
        return raw_body
    return str(exc.reason)


class OllamaClient:
    """Local Ollama LLM adapter calling POST /api/chat directly."""

    def __init__(
        self,
        *,
        base_url: str = DEFAULT_OLLAMA_BASE_URL,
        model: str = DEFAULT_OLLAMA_MODEL,
        timeout_s: float = DEFAULT_OLLAMA_TIMEOUT_S,
        transport: _HTTPTransport | None = None,
    ) -> None:
        cleaned_url = base_url.strip().rstrip("/")
        parsed = urllib.parse.urlparse(cleaned_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError(
                f"Invalid Ollama base_url {base_url!r}: expected http(s)://host[:port]."
            )
        cleaned_model = model.strip()
        if not cleaned_model:
            raise ValueError("Ollama model must not be empty.")
        if (
            isinstance(timeout_s, bool)
            or not math.isfinite(timeout_s)
            or timeout_s <= 0
        ):
            raise ValueError("Ollama timeout_s must be a positive finite number.")

        self._chat_url = f"{cleaned_url}/api/chat"
        self._model = cleaned_model
        self._timeout_s = float(timeout_s)
        self._transport: _HTTPTransport = (
            transport if transport is not None else _urlopen_direct_loopback
        )

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        temperature: float = 0.0,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> LLMResponse:
        body: dict[str, Any] = {
            "model": self._model,
            "messages": _to_ollama_messages(messages),
            "stream": False,
            "options": {"temperature": temperature},
        }
        if tools:
            body["tools"] = _to_ollama_tools(tools)

        request = urllib.request.Request(
            self._chat_url,
            data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )

        started = time.perf_counter()
        try:
            with self._transport(request, timeout=self._timeout_s) as response:
                raw_bytes = response.read()
        except urllib.error.HTTPError as exc:
            detail = _extract_ollama_http_error(exc)
            raise LLMError(f"Ollama API error ({exc.code}): {detail}") from exc
        except (
            urllib.error.URLError,
            http.client.HTTPException,
            TimeoutError,
            OSError,
        ) as exc:
            reason = exc.reason if isinstance(exc, urllib.error.URLError) else exc
            raise LLMError(
                f"Impossible de joindre le serveur Ollama sur {self._chat_url} ({reason}). "
                "Vérifiez qu'Ollama est démarré (ex. `ollama serve`)."
            ) from exc
        elapsed_ms = (time.perf_counter() - started) * 1000.0

        try:
            payload = json.loads(raw_bytes.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise LLMError(
                f"Invalid JSON returned by Ollama /api/chat ({self._chat_url}): {exc}"
            ) from exc

        if not isinstance(payload, dict):
            raise LLMError("Invalid Ollama /api/chat response: expected a JSON object.")
        if payload.get("error"):
            raise LLMError(f"Ollama API error: {payload['error']}")

        message = payload.get("message")
        if not isinstance(message, dict):
            raise LLMError(
                "Invalid Ollama /api/chat response: missing 'message' object."
            )

        raw_content = message.get("content", "")
        if raw_content is None:
            text = ""
        elif isinstance(raw_content, str):
            text = raw_content
        else:
            raise LLMError(
                "Invalid Ollama /api/chat response: 'message.content' must be a string."
            )

        tool_calls = _parse_ollama_tool_calls(message.get("tool_calls"))
        prompt_tokens = _optional_int(payload.get("prompt_eval_count"))
        completion_tokens = _optional_int(payload.get("eval_count"))

        return LLMResponse(
            text=text,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            latency_ms=elapsed_ms,
            model=self._model,
            tool_calls=tool_calls,
        )


def create_llm_client(
    settings: Settings,
    provider: LLMProvider = "gemini",
    model_override: str | None = None,
) -> LLMClient:
    """Instantiate the configured LLM provider adapter from application settings."""
    if provider == "gemini":
        return GeminiClient(
            api_key=settings.gemini_api_key,
            model=settings.gemini_model if model_override is None else model_override,
        )
    if provider == "ollama":
        return OllamaClient(
            base_url=settings.ollama_base_url,
            model=settings.ollama_model if model_override is None else model_override,
            timeout_s=settings.ollama_timeout_s,
        )
    raise ValueError(f"Unsupported LLM provider: {provider!r}")
