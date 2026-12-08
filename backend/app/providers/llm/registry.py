"""Select text providers without probing their external services."""

from collections.abc import Iterable

from app.core.config import Settings
from app.core.exceptions import NotFoundError
from app.providers.llm.base import LLMProvider
from app.providers.llm.fake import FakeProvider
from app.providers.llm.ollama import OllamaProvider
from app.schemas.llm import ProviderInfo


class ProviderRegistry:
    def __init__(self, providers: Iterable[LLMProvider]) -> None:
        self._providers = {provider.info.id: provider for provider in providers}

    def list(self) -> list[ProviderInfo]:
        return [provider.info for provider in self._providers.values()]

    def get(self, provider_id: str) -> LLMProvider:
        try:
            return self._providers[provider_id]
        except KeyError:
            raise NotFoundError("LLM provider was not found.") from None


def build_registry(settings: Settings) -> ProviderRegistry:
    return ProviderRegistry(
        [
            FakeProvider(),
            OllamaProvider(
                str(settings.ollama_base_url),
                settings.ollama_connect_timeout,
                settings.ollama_read_timeout,
            ),
        ]
    )
