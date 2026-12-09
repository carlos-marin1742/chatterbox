from collections.abc import Iterator
from io import BytesIO
from pathlib import Path
from time import monotonic, sleep
from typing import Any
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from PIL import Image, PngImagePlugin

from app.core.config import Settings
from app.main import create_app
from app.schemas.images import ImageGenerationResult, ManualImageScores
from app.services.images.engine import ImageInputError
from app.services.images.evaluation import load_fixture, record_manual_review

BASE = "/api/v1/playground/images"
REQUEST = {"prompt": "A fictional adult portrait", "settings": {"width": 144, "height": 128}}


def raster(format: str = "PNG", size: tuple[int, int] = (32, 40)) -> bytes:
    with Image.new("RGB", size, "orange") as image, BytesIO() as output:
        options = {}
        if format == "PNG":
            metadata = PngImagePlugin.PngInfo()
            metadata.add_text("description", "Strip this private image metadata.")
            options["pnginfo"] = metadata
        image.save(output, format=format, **options)
        return output.getvalue()


def settings_for(tmp_path: Path, **overrides: Any) -> Settings:
    return Settings(
        _env_file=None,
        **{
            "environment": "test",
            "image_playground_enabled": True,
            "image_media_dir": tmp_path / "media",
            "image_fake_delay_seconds": 0.02,
            **overrides,
        },
    )


@pytest.fixture
def image_client(tmp_path: Path) -> Iterator[TestClient]:
    with TestClient(create_app(settings_for(tmp_path))) as client:
        yield client


def finish(client: TestClient, job_id: str) -> dict[str, Any]:
    deadline = monotonic() + 4
    while monotonic() < deadline:
        response = client.get(f"{BASE}/jobs/{job_id}/result")
        if response.status_code != 409:
            assert response.status_code == 200, response.text
            return response.json()
        sleep(0.01)
    pytest.fail("image job did not finish")


def test_discovery_openapi_and_independent_opt_in(image_client: TestClient) -> None:
    providers = image_client.get(f"{BASE}/providers").json()
    assert [provider["id"] for provider in providers] == ["fake"]
    assert providers[0]["synthetic"] is True
    capabilities = providers[0]["capabilities"]
    assert all(
        capabilities[key]
        for key in ("text_to_image", "seed", "dimensions", "progress", "cancellation")
    )
    assert not any(
        capabilities[key]
        for key in (
            "image_to_image",
            "reference_conditioning",
            "multiple_references",
            "negative_prompt",
            "inference_steps",
            "guidance_scale",
        )
    )
    models = image_client.get(f"{BASE}/providers/fake/models").json()
    assert [(model["id"], model["version"]) for model in models] == [
        ("fake-pattern", "1"),
        ("fake-error", "1"),
    ]
    assert image_client.get("/api/v1/playground/providers").status_code == 404
    schema = image_client.get("/openapi.json").json()
    assert (
        "example"
        in schema["paths"][f"{BASE}/jobs"]["post"]["responses"]["202"]["content"][
            "application/json"
        ]
    )
    assert (
        "application/octet-stream"
        in schema["paths"][f"{BASE}/references"]["post"]["requestBody"]["content"]
    )


@pytest.mark.parametrize(("environment", "enabled"), [("development", False), ("production", True)])
def test_images_disabled_by_default_and_in_production(
    tmp_path: Path, environment: str, enabled: bool
) -> None:
    settings = settings_for(tmp_path, environment=environment, image_playground_enabled=enabled)
    with TestClient(create_app(settings)) as client:
        assert client.get(f"{BASE}/providers").status_code == 404
        assert not any(
            path.startswith(BASE) for path in client.get("/openapi.json").json()["paths"]
        )
        assert client.get("/health").status_code == 200
        assert not settings.image_media_dir.exists()


def test_job_metadata_reproducibility_asset_retrieval_and_deletion(
    image_client: TestClient,
) -> None:
    correlation = str(uuid4())
    response = image_client.post(
        f"{BASE}/jobs", json=REQUEST, headers={"X-Request-ID": correlation}
    )
    assert response.status_code == 202
    queued = response.json()
    job_id = queued["job_id"]
    assert queued["request_id"] == response.headers["X-Request-ID"] == correlation
    assert response.headers["Location"] == f"{BASE}/jobs/{job_id}"
    assert queued["state"] == "queued"
    assert queued["progress"] is None

    result = finish(image_client, job_id)
    assert result["job"]["state"] == "succeeded"
    assert result["job"]["progress"]["fraction"] == 1
    assert result["job"]["started_at"] and result["job"]["finished_at"]
    metadata = result["metadata"]
    assert metadata["request"]["provider"] == "fake"
    assert metadata["request"]["prompt"] == REQUEST["prompt"]
    assert metadata["request"]["settings"]["width"] == 144
    assert metadata["request"]["settings"]["seed"] is None
    assert metadata["request"]["model"] == "fake-pattern"
    assert metadata["model_version"] == "1"
    assert metadata["workflow"] == {"id": "synthetic-test-pattern", "version": "1"}
    assert metadata["effective_seed"] == 0
    assert metadata["synthetic"] is True
    assert all(metric is None for metric in metadata["provider_metrics"].values())
    measured = metadata["measured"]
    assert measured["total_duration_ms"] >= measured["generation_duration_ms"] > 0
    assert measured["queue_duration_ms"] >= 0

    descriptor = result["outputs"][0]
    asset_url = f"{BASE}/assets/{descriptor['asset_id']}"
    asset = image_client.get(asset_url)
    assert asset.headers["content-type"] == "image/png"
    assert asset.headers["cache-control"] == "no-store"
    assert asset.headers["x-content-type-options"] == "nosniff"
    assert asset.headers["x-chatterbox-synthetic"] == "true"
    assert descriptor["job_id"] == job_id
    assert descriptor["size_bytes"] == len(asset.content)
    with Image.open(BytesIO(asset.content)) as image:
        assert image.size == (144, 128)
        assert image.format == "PNG"
        band = image.crop((0, 44, 144, 85))
        assert (255, 255, 255) in band.get_flattened_data()
    assert image_client.delete(asset_url).status_code == 204
    assert image_client.get(asset_url).status_code == 404
    assert image_client.get(f"{BASE}/jobs/{job_id}/result").json()["outputs"] == [descriptor]
    assert image_client.post(f"{BASE}/jobs/{job_id}/cancel").json()["state"] == "succeeded"


@pytest.mark.parametrize(
    ("fields", "status", "error"),
    [
        ({"provider": "missing"}, 404, "not_found"),
        ({"model": "missing"}, 404, "not_found"),
        ({"prompt": "   "}, 422, "validation_error"),
        ({"prompt": "x" * 4001}, 422, "validation_error"),
        ({"settings": {"seed": True}}, 422, "validation_error"),
        ({"settings": {"seed": -1}}, 422, "validation_error"),
        ({"settings": {"inference_steps": 151}}, 422, "validation_error"),
        ({"settings": {"guidance_scale": -1}}, 422, "validation_error"),
        ({"settings": {"width": 127}}, 422, "validation_error"),
        ({"settings": {"width": 2049}}, 422, "invalid_image_request"),
        ({"settings": {"image_count": 0}}, 422, "validation_error"),
        ({"settings": {"image_count": 5}}, 422, "invalid_image_request"),
        ({"provider_url": "http://127.0.0.1/"}, 422, "validation_error"),
        ({"settings": {"inference_steps": 5}}, 422, "unsupported_image_settings"),
        ({"settings": {"guidance_scale": 5}}, 422, "unsupported_image_settings"),
        ({"negative_prompt": "warm colors"}, 422, "unsupported_image_settings"),
        ({"reference_asset_ids": [str(uuid4())]}, 422, "unsupported_image_settings"),
        ({"mode": "image_to_image"}, 422, "validation_error"),
        (
            {"mode": "image_to_image", "reference_asset_ids": [str(uuid4())]},
            422,
            "unsupported_image_settings",
        ),
    ],
)
def test_invalid_and_unsupported_generation_inputs(
    image_client: TestClient, fields: dict[str, object], status: int, error: str
) -> None:
    response = image_client.post(f"{BASE}/jobs", json={**REQUEST, **fields})
    assert response.status_code == status
    assert response.json()["error"]["code"] == error
    assert response.headers["X-Request-ID"]
    assert '"input":' not in response.text


def test_failed_job_records_error_and_never_produces_fallback(image_client: TestClient) -> None:
    response = image_client.post(f"{BASE}/jobs", json={**REQUEST, "model": "fake-error"})
    assert response.status_code == 202
    result = finish(image_client, response.json()["job_id"])
    assert result["job"]["state"] == "failed"
    assert 0 < result["job"]["progress"]["fraction"] < 1
    assert result["job"]["error"]["error"]["code"] == "image_provider_error"
    assert result["metadata"]["request"]["model"] == "fake-error"
    assert result["outputs"] == []


@pytest.mark.parametrize(
    ("format", "mime"), [("PNG", "image/png"), ("JPEG", "image/jpeg"), ("WEBP", "image/webp")]
)
def test_reference_upload_decodes_and_strips_metadata(
    image_client: TestClient, format: str, mime: str
) -> None:
    uploaded = image_client.post(
        f"{BASE}/references",
        content=raster(format) + b"trailing data",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert uploaded.status_code == 201, uploaded.text
    media = uploaded.json()
    assert media["kind"] == "reference"
    assert media["media_type"] == mime
    assert media["width"] == 32 and media["height"] == 40
    assert media["job_id"] is None and not media["synthetic"]
    assert len(media["sha256"]) == 64
    asset = image_client.get(uploaded.headers["Location"])
    assert asset.headers["content-type"] == mime
    assert b"trailing data" not in asset.content
    with Image.open(BytesIO(asset.content)) as decoded:
        assert decoded.size == (32, 40)
        assert decoded.format == format
        assert "description" not in decoded.info
    assert image_client.delete(uploaded.headers["Location"]).status_code == 204


def test_upload_rejects_invalid_large_and_unsafe_inputs(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, image_max_dimension=128, image_max_upload_bytes=1024)
    with TestClient(create_app(settings)) as client:
        for data in (
            b"",
            b"<svg></svg>",
            b"MZ\x00",
            raster()[:40],
            raster(size=(129, 16)),
            raster("GIF"),
        ):
            response = client.post(
                f"{BASE}/references", content=data, headers={"Content-Type": "image/png"}
            )
            assert response.status_code == 422, response.text
            assert response.json()["error"]["code"] == "invalid_image"
        response = client.post(
            f"{BASE}/references",
            content=iter([b"a" * 512, b"b" * 513]),
            headers={"Content-Type": "image/png"},
        )
        assert response.status_code == 413
        assert response.json()["error"]["code"] == "image_upload_too_large"
        assert (
            client.post(
                f"{BASE}/references", content=raster(), headers={"Content-Type": "text/plain"}
            ).status_code
            == 415
        )
        for url in ("%2e%2e%5c.env", "C%3a%5cWindows%5cwin.ini", str(uuid4())):
            assert client.get(f"{BASE}/assets/{url}").status_code in (404, 422)
            assert client.delete(f"{BASE}/assets/{url}").status_code in (404, 422)
    assert not list(settings.image_media_dir.iterdir())


def test_evaluation_fixtures_and_synthetic_scoring_guard(image_client: TestClient) -> None:
    fixture = load_fixture()
    assert (fixture.schema_version, fixture.version, fixture.character.age) == (1, 1, 32)
    assert len(fixture.scenarios) == 10
    assert len({scenario.scene for scenario in fixture.scenarios}) == 10
    shared = fixture.request_fields("pottery-class")
    assert "fictional 34-year-old adult" in shared["prompt"]
    response = image_client.post(
        f"{BASE}/jobs",
        json={
            **fixture.request_fields("canonical-portrait"),
            "settings": {"width": 128, "height": 128},
        },
    )
    assert response.status_code == 202
    result = ImageGenerationResult.model_validate(finish(image_client, response.json()["job_id"]))
    assert result.metadata.request.evaluation_scenario.scenario_id == "canonical-portrait"
    with pytest.raises(ImageInputError, match="Synthetic"):
        record_manual_review(result, ManualImageScores(image_realism=5), "Fixture only")
