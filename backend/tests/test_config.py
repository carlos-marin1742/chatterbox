import os

import pytest
from pydantic import ValidationError

from app.core.config import Settings


def test_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in [k for k in os.environ if k.startswith("CHATTERBOX_")]:
        monkeypatch.delenv(key)
    s = Settings(_env_file=None)
    assert s.app_name == "Chatterbox"
    assert s.environment == "development"
    assert s.debug is False
    assert s.log_level == "INFO"
    assert s.database_url is None
    assert s.cors_origins == []
    assert s.llm_provider == "ollama"
    assert s.llm_model is None
    assert str(s.ollama_base_url) == "http://127.0.0.1:11434/"
    assert not s.playground_available


def test_env_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CHATTERBOX_ENVIRONMENT", "production")
    monkeypatch.setenv("CHATTERBOX_CORS_ORIGINS", "http://a.test, http://b.test")
    monkeypatch.setenv("CHATTERBOX_DATABASE_URL", "")
    s = Settings(_env_file=None)
    assert s.environment == "production"
    assert s.cors_origins == ["http://a.test", "http://b.test"]
    assert s.database_url is None


def test_invalid_environment_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="staging")  # type: ignore[arg-type]


def test_wildcard_cors_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, cors_origins=["*"])


@pytest.mark.parametrize(
    "url",
    ["file:///tmp/ollama", "http://user:secret@localhost", "http://localhost/api?key=secret"],
)
def test_ollama_base_url_rejects_credentials_and_invalid_urls(url: str) -> None:
    with pytest.raises(ValidationError):
        Settings(_env_file=None, ollama_base_url=url)
