"""Offline deterministic chat fixtures with whitespace-token accounting."""

from collections.abc import AsyncGenerator

from app.providers.llm.base import (
    LLMRequest,
    ModelNotFoundError,
    ProviderChunk,
    ProviderCompletion,
    ProviderDelta,
    ProviderError,
    ProviderFinished,
)
from app.schemas.llm import GenerationOption, ModelInfo, ProviderInfo, ProviderMetrics


class FakeProvider:
    info = ProviderInfo(
        id="fake",
        description="Deterministic test responses with synthetic token counts.",
        generation_options=[GenerationOption.MAX_OUTPUT_TOKENS],
    )
    model_ids = ("fake-echo", "fake-brief", "fake-error")

    async def list_models(self) -> list[ModelInfo]:
        return [ModelInfo(id=model) for model in self.model_ids]

    def _completion(self, request: LLMRequest) -> ProviderCompletion:
        if request.model not in self.model_ids:
            raise ModelNotFoundError("Fake model was not found.")
        conversation = request.conversation
        words = (
            ["Fake", "reply:", *conversation.messages[-1].content.split()]
            if request.model == "fake-echo"
            else ["Fake", "conversation", "received."]
        )
        limit = request.settings.max_output_tokens
        prompt_tokens = len((conversation.system_prompt or "").split()) + sum(
            len(message.content.split()) for message in conversation.messages
        )
        return ProviderCompletion(
            content=" ".join(words[:limit]),
            finish_reason="length" if len(words) > limit else "stop",
            metrics=ProviderMetrics(
                prompt_tokens=prompt_tokens,
                generated_tokens=min(len(words), limit),
            ),
        )

    async def complete(self, request: LLMRequest) -> ProviderCompletion:
        if request.model == "fake-error":
            raise ProviderError("Simulated fake provider failure.")
        return self._completion(request)

    async def stream(self, request: LLMRequest) -> AsyncGenerator[ProviderChunk, None]:
        completion = self._completion(request)
        for index, word in enumerate(completion.content.split()):
            yield ProviderDelta(content=word if index == 0 else f" {word}")
            if request.model == "fake-error":
                raise ProviderError("Simulated fake provider failure.")
        yield ProviderFinished(completion.finish_reason, completion.metrics)
