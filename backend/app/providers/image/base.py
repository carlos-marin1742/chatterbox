"""Image adapter contract. Providers receive reference bytes, never storage paths."""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from app.core.exceptions import AppError
from app.schemas.images import (
    ImageGenerationRequest,
    ImageModelInfo,
    ImageProviderInfo,
    ProviderMetrics,
    ReferenceImageMetadata,
    WorkflowInfo,
)


class ImageProviderError(AppError):
    status_code = 502
    code = "image_provider_error"


@dataclass(frozen=True, slots=True)
class ImageReference:
    metadata: ReferenceImageMetadata
    data: bytes


@dataclass(frozen=True, slots=True)
class ImageProviderRequest:
    generation: ImageGenerationRequest
    references: tuple[ImageReference, ...] = ()


@dataclass(frozen=True, slots=True)
class ImageProviderResult:
    images: tuple[bytes, ...]
    effective_seed: int | None = None
    model_version: str | None = None
    workflow: WorkflowInfo | None = None
    metrics: ProviderMetrics = field(default_factory=ProviderMetrics)


class ImageProvider(Protocol):
    @property
    def info(self) -> ImageProviderInfo: ...

    async def list_models(self) -> list[ImageModelInfo]: ...

    async def generate(
        self, request: ImageProviderRequest, report_progress: Callable[[float], None]
    ) -> ImageProviderResult:
        """Report progress on the caller's event loop and honor asyncio cancellation.

        Cancel any upstream job before propagating cancellation when supported.
        Only raise ImageProviderError with a safe, normalized message.
        """
        ...
