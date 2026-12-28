"""Shared deterministic test doubles for external LLM boundaries."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from text_to_sql.llm import LLMMessage, LLMResponse, ToolCall, ToolDefinition


@dataclass(frozen=True)
class ScriptedTurn:
    text: str = ""
    tool_calls: tuple[ToolCall, ...] = ()
    prompt_tokens: int | None = 120
    completion_tokens: int | None = 25
    latency_ms: float = 12.5


class ScriptedLLM:
    """Deterministic LLMClient fake for testing ask and CLI seams."""

    def __init__(
        self,
        responses: Sequence[str | ScriptedTurn],
        *,
        model: str = "scripted-test-model",
    ) -> None:
        self._responses: list[str | ScriptedTurn] = list(responses)
        self._model = model
        self.received_messages: list[tuple[LLMMessage, ...]] = []
        self.received_tools: list[tuple[ToolDefinition, ...] | None] = []

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        temperature: float = 0.0,
        tools: Sequence[ToolDefinition] | None = None,
    ) -> LLMResponse:
        _ = temperature
        self.received_messages.append(tuple(messages))
        self.received_tools.append(tuple(tools) if tools is not None else None)
        item = self._responses.pop(0)
        turn = item if isinstance(item, ScriptedTurn) else ScriptedTurn(text=item)
        return LLMResponse(
            text=turn.text,
            prompt_tokens=turn.prompt_tokens,
            completion_tokens=turn.completion_tokens,
            latency_ms=turn.latency_ms,
            model=self._model,
            tool_calls=turn.tool_calls,
        )
