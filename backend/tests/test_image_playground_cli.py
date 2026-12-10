import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.image_playground_cli import main
from app.main import create_app
from tests.test_image_playground import raster, settings_for


def test_scenario_listing_uses_the_bundled_fixture(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["scenarios"]) == 0
    fixture = json.loads(capsys.readouterr().out)
    assert fixture["version"] == 2
    assert len(fixture["scenarios"]) == 17


def test_cli_calls_the_same_playground_and_exports(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.chdir(tmp_path)
    client_class = httpx.Client
    settings = settings_for(tmp_path, image_fake_delay_seconds=0.5, log_level="WARNING")
    with TestClient(create_app(settings)) as api:

        def forward(request: httpx.Request) -> httpx.Response:
            assert request.url.host == "127.0.0.1" and request.url.port == 8111
            return api.request(
                request.method, request.url.path, headers=request.headers, content=request.read()
            )

        def build_client(**kwargs: Any) -> httpx.Client:
            assert kwargs["trust_env"] is False
            return client_class(transport=httpx.MockTransport(forward), **kwargs)

        monkeypatch.setattr(httpx, "Client", build_client)

        def command(*args: str, expected: int = 0) -> Any:
            assert main(["--port", "8111", *args]) == expected
            captured = capsys.readouterr()
            return json.loads(captured.out) if captured.out else captured.err

        assert command("providers")[0]["id"] == "fake"
        assert command("capabilities", "--provider", "fake")[0]["id"] == "fake-pattern"
        result = command(
            "submit",
            "--scenario",
            "canonical-portrait",
            "--seed",
            "15",
            "--width",
            "128",
            "--height",
            "128",
            "--wait",
        )
        job = result["job"]["job_id"]
        assert result["metadata"]["effective_seed"] == 15
        assert command("result", job) == result
        assert command("status", job)["state"] == "succeeded"
        assert command("export", job, "run.json") == {
            "export": str(Path("evaluation-results") / "run.json")
        }
        assert json.loads((tmp_path / "evaluation-results" / "run.json").read_text()) == result
        assert "Could not access a local file" in command("export", job, "run.json", expected=1)

        local = tmp_path / "reference.png"
        local.write_bytes(raster())
        uploaded = command("upload", str(local))
        assert uploaded["kind"] == "reference"
        queued = command("submit", "--prompt", "A fictional adult")
        assert command("cancel", queued["job_id"])["cancellation_requested"]
        cancelled = command("wait", queued["job_id"], expected=1)
        assert cancelled["job"]["state"] == "cancelled"
        assert "unsupported_image_settings" in command(
            "submit",
            "--prompt",
            "A fictional adult",
            "--reference",
            uploaded["asset_id"],
            expected=1,
        )


def test_cli_rejects_unsafe_export_names(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit, match="2"):
        main(["export", "dcbb73ce-7af1-4f6a-8f76-ca2fd9add01f", "../escape.json"])
    assert "JSON filename" in capsys.readouterr().err
