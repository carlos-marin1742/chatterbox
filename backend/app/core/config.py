"""Environment-driven application settings."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, HttpUrl, StringConstraints, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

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

    @property
    def playground_available(self) -> bool:
        return self.playground_enabled and self.environment != "production"

    @field_validator("database_url", "llm_model", mode="before")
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

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_cors_origins(cls, value: object) -> object:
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
