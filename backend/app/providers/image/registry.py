"""Discover and select explicitly registered image adapters."""

from collections.abc import Iterable

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.providers.image.base import ImageProvider
from app.providers.image.fake import FakeImageProvider
from app.providers.image.openai import OpenAIImageProvider
from app.schemas.images import ImageProviderInfo


class ImageProviderRegistry:
    def __init__(self, providers: Iterable[ImageProvider]) -> None:
        self._providers: dict[str, ImageProvider] = {}
        for provider in providers:
            if provider.info.id in self._providers:
                raise ValueError("Duplicate image provider ID.")
            self._providers[provider.info.id] = provider

    def list(self) -> list[ImageProviderInfo]:
        return [provider.info for provider in self._providers.values()]

    def get(self, provider_id: str) -> ImageProvider:
        try:
            return self._providers[provider_id]
        except KeyError:
            raise NotFoundError("Image provider was not found.") from None


def build_registry(settings: Settings) -> ImageProviderRegistry:
    providers: list[ImageProvider] = [FakeImageProvider(settings.image_fake_delay_seconds)]
    if settings.openai_image_enabled and settings.environment != "production":
        providers.append(OpenAIImageProvider(settings))
    return ImageProviderRegistry(providers)
