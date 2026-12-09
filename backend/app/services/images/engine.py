"""Validate and execute normalized image requests independently of chat."""

from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.providers.image.base import (
    ImageProvider,
    ImageProviderError,
    ImageProviderRequest,
    ImageProviderResult,
    ImageReference,
)
from app.providers.image.registry import ImageProviderRegistry
from app.schemas.images import (
    GenerationMode,
    ImageGenerationRequest,
    ImageModelInfo,
    ImageProviderInfo,
    ProviderCapabilities,
    ReferenceImageMetadata,
)
from app.services.images.storage import MediaStorage


class ImageInputError(AppError):
    status_code = 422
    code = "invalid_image_request"


class UnsupportedImageSettingError(ImageInputError):
    code = "unsupported_image_settings"


@dataclass(frozen=True, slots=True)
class PreparedImage:
    provider: ImageProvider
    request: ImageGenerationRequest
    capabilities: ProviderCapabilities
    dimensions: tuple[int, int]
    references: tuple[ReferenceImageMetadata, ...]
    model_version: str | None


class ImageEngine:
    def __init__(
        self, settings: Settings, registry: ImageProviderRegistry, storage: MediaStorage
    ) -> None:
        self._settings = settings
        self._registry = registry
        self._storage = storage
        self._registry.get(settings.image_provider)

    def list_providers(self) -> list[ImageProviderInfo]:
        return self._registry.list()

    async def list_models(self, provider_id: str) -> list[ImageModelInfo]:
        return await self._registry.get(provider_id).list_models()

    async def prepare(self, request: ImageGenerationRequest) -> PreparedImage:
        provider = self._registry.get(request.provider or self._settings.image_provider)
        model_id = request.model or provider.info.default_model
        capabilities = provider.info.capabilities
        version = None
        if model_id is not None:
            model = next(
                (item for item in await provider.list_models() if item.id == model_id), None
            )
            if model is None:
                raise NotFoundError("Image model was not found for the selected provider.")
            capabilities, version = model.capabilities, model.version

        settings = request.settings
        requested_options = {
            request.mode.value: True,
            "reference_conditioning": (
                request.mode == GenerationMode.TEXT_TO_IMAGE and bool(request.reference_asset_ids)
            ),
            "multiple_references": len(request.reference_asset_ids) > 1,
            "negative_prompt": request.negative_prompt is not None,
            "seed": settings.seed is not None,
            "dimensions": settings.width is not None or settings.height is not None,
            "inference_steps": settings.inference_steps is not None,
            "guidance_scale": settings.guidance_scale is not None,
        }
        unsupported = [
            key
            for key, used in requested_options.items()
            if used and not getattr(capabilities, key)
        ]
        if unsupported:
            raise UnsupportedImageSettingError(
                "The selected image target does not support all requested settings.",
                details={"settings": unsupported},
            )
        if settings.image_count > min(self._settings.image_max_images, capabilities.max_images):
            raise ImageInputError("Image count exceeds the allowed limit.")

        maximum = min(capabilities.max_dimension, self._settings.image_max_dimension)
        step = capabilities.dimension_step
        capped_default = maximum - maximum % step
        default_width, default_height = capabilities.default_width, capabilities.default_height
        if capabilities.dimensions:
            default_width = min(default_width, capped_default)
            default_height = min(default_height, capped_default)
        width = settings.width if settings.width is not None else default_width
        height = settings.height if settings.height is not None else default_height
        if any(not capabilities.min_dimension <= d <= maximum or d % step for d in (width, height)):
            raise ImageInputError(
                "Dimensions fall outside the allowed range or increment.",
                details={"minimum": capabilities.min_dimension, "maximum": maximum, "step": step},
            )

        references = []
        for asset_id in request.reference_asset_ids:
            asset = await self._storage.describe(asset_id)
            if asset.kind != "reference":
                raise ImageInputError("Reference IDs must identify uploaded reference images.")
            references.append(asset)
        normalized = request.model_copy(
            update={
                "provider": provider.info.id,
                "model": model_id,
                "settings": settings.model_copy(update={"width": width, "height": height}),
            }
        )
        return PreparedImage(
            provider, normalized, capabilities, (width, height), tuple(references), version
        )

    async def generate(
        self, prepared: PreparedImage, report_progress: Callable[[float], None]
    ) -> ImageProviderResult:
        references = []
        for expected in prepared.references:
            metadata, data = await self._storage.read(expected.asset_id)
            if metadata.kind != "reference" or metadata.sha256 != expected.sha256:
                raise ImageInputError("A reference image changed after job submission.")
            references.append(ImageReference(expected, data))
        result = await prepared.provider.generate(
            ImageProviderRequest(prepared.request, tuple(references)), report_progress
        )
        if len(result.images) != prepared.request.settings.image_count:
            raise ImageProviderError("The image provider returned an unexpected number of outputs.")
        if result.effective_seed is not None and not 0 <= result.effective_seed <= 2**32 - 1:
            raise ImageProviderError("The image provider returned an invalid effective seed.")
        return result
