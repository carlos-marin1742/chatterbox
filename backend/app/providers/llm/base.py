"""Provider contract for text chat, with normalized chunks and terminal metrics."""

from collections.abc import AsyncGenerator
from dataclasses import dataclass, field
from typing import Protocol

from app.core.exceptions import AppError
from app.schemas.llm import (
    ConversationInput,
    GenerationSettings,
    ModelInfo,
    ProviderInfo,
    ProviderMetrics,
)


class ProviderError(AppError):
    status_code = 502
    code = "provider_error"


class ProviderUnavailableError(ProviderError):
    status_code = 503
    code = "provider_unavailable"


class ProviderTimeoutError(ProviderError):
    status_code = 504
    code = "provider_timeout"


class ModelNotFoundError(ProviderError):
    status_code = 404
    code = "model_not_found"


class InterruptedStreamError(ProviderError):
    code = "provider_stream_interrupted"


@dataclass(frozen=True, slots=True)
class LLMRequest:
    model: str
    conversation: ConversationInput
    settings: GenerationSettings


@dataclass(frozen=True, slots=True)
class ProviderCompletion:
    content: str
    finish_reason: str | None = None
    metrics: ProviderMetrics = field(default_factory=ProviderMetrics)


@dataclass(frozen=True, slots=True)
class ProviderDelta:
    content: str


@dataclass(frozen=True, slots=True)
class ProviderFinished:
    finish_reason: str | None
    metrics: ProviderMetrics


type ProviderChunk = ProviderDelta | ProviderFinished


class LLMProvider(Protocol):
    @property
    def info(self) -> ProviderInfo: ...

    async def list_models(self) -> list[ModelInfo]: ...

    async def complete(self, request: LLMRequest) -> ProviderCompletion: ...

    def stream(self, request: LLMRequest) -> AsyncGenerator[ProviderChunk, None]: ...
