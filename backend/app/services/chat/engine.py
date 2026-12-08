"""Validate normalized chat inputs and select an LLM provider."""

from dataclasses import dataclass
from time import perf_counter

from app.core.config import Settings
from app.core.exceptions import AppError
from app.providers.llm.base import LLMProvider, LLMRequest
from app.providers.llm.registry import ProviderRegistry, build_registry
from app.schemas.llm import (
    ChatRequest,
    ConversationInput,
    ExecutionResult,
    GenerationSettings,
    MeasuredMetrics,
    ModelInfo,
    ProviderInfo,
)


class ChatInputError(AppError):
    status_code = 422
    code = "invalid_chat_input"


class UnsupportedSettingsError(ChatInputError):
    code = "unsupported_generation_settings"


@dataclass(frozen=True, slots=True)
class PreparedChat:
    provider: LLMProvider
    request: LLMRequest


class ChatEngine:
    def __init__(self, settings: Settings, registry: ProviderRegistry) -> None:
        self._settings = settings
        self._registry = registry

    @property
    def default_provider(self) -> str:
        return self._settings.llm_provider

    @property
    def default_model(self) -> str | None:
        return self._settings.llm_model

    def list_providers(self) -> list[ProviderInfo]:
        return self._registry.list()

    async def list_models(self, provider_id: str) -> list[ModelInfo]:
        return await self._registry.get(provider_id).list_models()

    def validate_conversation(self, conversation: ConversationInput) -> None:
        settings = self._settings
        messages = conversation.messages
        if len(messages) > settings.llm_max_messages:
            raise ChatInputError("Conversation exceeds the message count limit.")
        lengths = [len(message.content) for message in messages]
        if conversation.system_prompt is not None:
            lengths.append(len(conversation.system_prompt))
        if max(lengths) > settings.llm_max_message_chars:
            raise ChatInputError("A message or system prompt exceeds the character limit.")
        if sum(lengths) > settings.llm_max_conversation_chars:
            raise ChatInputError("Conversation exceeds the total character limit.")

    def prepare(
        self,
        conversation: ConversationInput,
        settings: GenerationSettings,
        provider_id: str | None,
        model: str | None,
    ) -> PreparedChat:
        self.validate_conversation(conversation)
        provider_id = provider_id or self.default_provider
        provider = self._registry.get(provider_id)
        if model is None and provider_id == self.default_provider:
            model = self.default_model
        if model is None:
            raise ChatInputError("Select a model or configure one for the default provider.")
        unsupported = set(settings.options()).difference(provider.info.generation_options)
        if unsupported:
            raise UnsupportedSettingsError(
                "The selected provider does not support all requested settings.",
                details={"settings": sorted(unsupported)},
            )
        return PreparedChat(provider, LLMRequest(model, conversation, settings))

    async def complete(self, request: ChatRequest) -> ExecutionResult:
        chat = self.prepare(request, request.settings, request.provider, request.model)
        start = perf_counter()
        completion = await chat.provider.complete(chat.request)
        return ExecutionResult(
            provider=chat.provider.info.id,
            model=chat.request.model,
            content=completion.content,
            finish_reason=completion.finish_reason,
            measured=MeasuredMetrics(total_latency_ms=(perf_counter() - start) * 1_000),
            reported=completion.metrics,
        )


def build_engine(settings: Settings) -> ChatEngine:
    return ChatEngine(settings, build_registry(settings))
