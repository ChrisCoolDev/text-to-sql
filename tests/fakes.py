"""Shared deterministic test doubles for external LLM boundaries."""

from __future__ import annotations

from collections.abc import Sequence

from text_to_sql.llm import LLMMessage, LLMResponse


class ScriptedLLM:
    """Deterministic LLMClient fake for testing ask and CLI seams."""

    def __init__(
        self,
        responses: Sequence[str],
        *,
        model: str = "scripted-test-model",
    ) -> None:
        self._responses = list(responses)
        self._model = model
        self.received_messages: list[tuple[LLMMessage, ...]] = []

    def generate(
        self,
        messages: Sequence[LLMMessage],
        *,
        temperature: float = 0.0,
    ) -> LLMResponse:
        _ = temperature
        self.received_messages.append(tuple(messages))
        text = self._responses.pop(0)
        return LLMResponse(
            text=text,
            prompt_tokens=120,
            completion_tokens=25,
            latency_ms=12.5,
            model=self._model,
        )
