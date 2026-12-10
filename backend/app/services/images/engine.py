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
    dimensions: tuple[int, int] | None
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
            "auto_size": settings.size == "auto",
        }
        unsupported = [
            key
            for key, used in requested_options.items()
            if used and not getattr(capabilities, key)
        ]
        unsupported.extend(
            option
            for option, value, allowed in (
                ("quality", settings.quality, capabilities.qualities),
                ("output_format", settings.output_format, capabilities.output_formats),
                ("input_fidelity", settings.input_fidelity, capabilities.input_fidelities),
            )
            if value is not None and value not in allowed
        )
        if unsupported:
            raise UnsupportedImageSettingError(
                "The selected image target does not support all requested settings.",
                details={"settings": unsupported},
            )
        if settings.image_count > min(self._settings.image_max_images, capabilities.max_images):
            raise ImageInputError("Image count exceeds the allowed limit.")
        if (
            capabilities.max_references is not None
            and len(request.reference_asset_ids) > capabilities.max_references
        ):
            raise ImageInputError("Reference image count exceeds the allowed limit.")
        if (
            request.reference_asset_ids
            and capabilities.requires_reference_authorization
            and request.reference_authorization is None
        ):
            raise ImageInputError("External reference transfer requires authorization.")
        if settings.input_fidelity is not None and not request.reference_asset_ids:
            raise ImageInputError("Input fidelity requires reference images.")

        dimensions = None if settings.size == "auto" else self._resolve_size(request, capabilities)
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
                "settings": settings.model_copy(
                    update={
                        "width": dimensions[0] if dimensions else None,
                        "height": dimensions[1] if dimensions else None,
                        "quality": settings.quality or capabilities.default_quality,
                        "output_format": settings.output_format
                        or capabilities.default_output_format,
                    }
                ),
            }
        )
        return PreparedImage(
            provider, normalized, capabilities, dimensions, tuple(references), version
        )

    def _resolve_size(
        self, request: ImageGenerationRequest, capabilities: ProviderCapabilities
    ) -> tuple[int, int]:
        settings = request.settings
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

        pixels = width * height
        if (
            (capabilities.min_pixels is not None and pixels < capabilities.min_pixels)
            or (capabilities.max_pixels is not None and pixels > capabilities.max_pixels)
            or (
                capabilities.max_aspect_ratio is not None
                and max(width, height) > capabilities.max_aspect_ratio * min(width, height)
            )
        ):
            raise ImageInputError("Image area or aspect ratio falls outside the allowed range.")
        return width, height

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
