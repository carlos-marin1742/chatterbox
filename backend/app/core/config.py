"""Environment-driven application settings."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, SecretStr, StringConstraints, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.schemas.images import ImageQuality

Environment = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


class Settings(BaseSettings):
    """Application settings, loaded from `CHATTERBOX_*` env vars and an optional `.env`."""

    model_config = SettingsConfigDict(
        env_prefix="CHATTERBOX_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Chatterbox"
    app_version: str = "0.1.0"
    environment: Environment = "development"
    debug: bool = False
    log_level: LogLevel = "INFO"
    database_url: str | None = None
    cors_origins: Annotated[list[str], NoDecode] = []
    playground_enabled: bool = False
    llm_provider: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)
    ] = "ollama"
    llm_model: (
        Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
        | None
    ) = None
    ollama_base_url: HttpUrl = HttpUrl("http://127.0.0.1:11434")
    ollama_connect_timeout: float = Field(default=5.0, gt=0, allow_inf_nan=False)
    ollama_read_timeout: float = Field(default=120.0, gt=0, allow_inf_nan=False)
    llm_max_messages: int = Field(default=64, ge=1, le=256)
    llm_max_message_chars: int = Field(default=8_000, ge=1, le=32_000)
    llm_max_conversation_chars: int = Field(default=32_000, ge=1, le=128_000)
    image_playground_enabled: bool = False
    image_provider: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")] = "fake"
    image_media_dir: Path = Path("media/image-playground")
    image_max_upload_bytes: int = Field(default=8 * 1024**2, ge=1, le=32 * 1024**2)
    image_max_dimension: int = Field(default=2048, ge=128, le=4096)
    image_max_images: int = Field(default=4, ge=1, le=8)
    image_max_queued_jobs: int = Field(default=8, ge=0, le=100)
    image_max_concurrent_jobs: int = Field(default=1, ge=1, le=4)
    image_job_timeout_seconds: float = Field(default=60, gt=0, le=3600)
    image_max_finished_jobs: int = Field(default=128, ge=1, le=1000)
    image_max_storage_bytes: int = Field(default=256 * 1024**2, ge=1)
    image_max_stored_assets: int = Field(default=256, ge=1, le=10_000)
    image_media_retention_hours: float = Field(default=24, ge=0, le=8760)
    image_fake_delay_seconds: float = Field(default=0.3, ge=0, le=3600)
    openai_image_enabled: bool = False
    openai_image_api_key: SecretStr | None = Field(default=None, exclude=True, repr=False)
    openai_image_model: str = "gpt-image-2.6-flare"
    openai_image_allowed_models: Annotated[tuple[str, ...], NoDecode] = (
        "gpt-image-2.6-flare",
        "gpt-image-2.6-sunburst",
    )
    openai_image_connect_timeout_seconds: float = Field(default=5, gt=0, le=3600)
    openai_image_generation_timeout_seconds: float = Field(default=90, gt=0, le=3600)
    openai_image_default_quality: ImageQuality = "low"
    openai_image_max_images: int = Field(default=1, ge=1, le=8)
    openai_image_max_references: int = Field(default=2, ge=1, le=4)
    openai_image_live_testing_enabled: bool = False

    @property
    def playground_available(self) -> bool:
        return self.playground_enabled and self.environment != "production"

    @property
    def image_playground_available(self) -> bool:
        return self.image_playground_enabled and self.environment in ("development", "test")

    @field_validator("database_url", "llm_model", "openai_image_api_key", mode="before")
    @classmethod
    def _blank_optional_string_is_none(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("ollama_base_url")
    @classmethod
    def _ollama_url_is_safe(cls, value: HttpUrl) -> HttpUrl:
        if (
            value.username is not None
            or value.password is not None
            or value.query is not None
            or value.fragment is not None
        ):
            raise ValueError(
                "Ollama base URL must not include credentials, a query, or a fragment."
            )
        return value

    @field_validator("cors_origins", "openai_image_allowed_models", mode="before")
    @classmethod
    def _split_csv(cls, value: object) -> object:
        if isinstance(value, str):
            return [origin.strip() for origin in value.split(",") if origin.strip()]
        return value

    @field_validator("cors_origins")
    @classmethod
    def _no_wildcard_origin(cls, value: list[str]) -> list[str]:
        if "*" in value:
            raise ValueError("Wildcard CORS origin is not allowed; list origins explicitly.")
        return value


@lru_cache
def get_settings() -> Settings:
    """Return the cached settings instance (override via FastAPI dependency in tests)."""
    return Settings()
