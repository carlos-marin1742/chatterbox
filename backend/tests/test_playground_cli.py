import json
from pathlib import Path

import pytest

from app import playground_cli
from app.core.config import Settings


@pytest.fixture(autouse=True)
def cli_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(
        _env_file=None, environment="test", llm_provider="fake", llm_model="fake-echo"
    )
    monkeypatch.setattr(playground_cli, "Settings", lambda: settings)


def test_cli_discovery(capsys: pytest.CaptureFixture[str]) -> None:
    assert playground_cli.main(["providers"]) == 0
    assert "ollama" in capsys.readouterr().out
    assert playground_cli.main(["models", "--provider", "fake"]) == 0
    assert "fake-echo" in capsys.readouterr().out
    assert playground_cli.main(["scenarios"]) == 0
    assert "greenhouse-reunion (v1)" in capsys.readouterr().out


def test_cli_comparison_export(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    args = [
        "compare",
        "--target",
        "fake=fake-error",
        "--target",
        "fake-echo",
        "--scenario",
        "observatory-date",
        "--max-output-tokens",
        "4",
        "--export",
        "comparison.json",
    ]
    assert playground_cli.main(args) == 0
    path = tmp_path / "evaluation-results" / "comparison.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    assert report["scenario"]["version"] == 1
    assert report["request"]["settings"]["max_output_tokens"] == 4
    assert report["results"][0]["error"]["error"]["code"] == "provider_error"
    assert report["results"][1]["finish_reason"] == "length"
    assert "Time to first content token" in capsys.readouterr().out
    assert playground_cli.main(args) == 1
    assert json.loads(path.read_text(encoding="utf-8")) == report


def test_cli_interactive_chat_export(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    inputs = iter(["Hello", "Goodbye", ":quit"])
    monkeypatch.setattr("builtins.input", lambda _: next(inputs))
    monkeypatch.chdir(tmp_path)
    assert playground_cli.main(["chat", "--export", "chat.json"]) == 0
    report = json.loads((tmp_path / "evaluation-results" / "chat.json").read_text(encoding="utf-8"))
    assert [message["role"] for message in report["messages"]] == [
        "user",
        "assistant",
        "user",
        "assistant",
    ]
    assert [turn["content"] for turn in report["turns"]] == [
        "Fake reply: Hello",
        "Fake reply: Goodbye",
    ]
    assert "Total latency" in capsys.readouterr().out
