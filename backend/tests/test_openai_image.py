import asyncio
import base64
import json
from functools import partial
from pathlib import Path
from threading import Event
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.image_playground_cli import main as cli_main
from app.main import create_app
from app.providers.image import registry
from app.providers.image.openai import OpenAIImageProvider
from tests.test_image_playground import BASE, finish, raster, settings_for

FLARE = "gpt-image-2.6-flare"
SUNBURST = "gpt-image-2.6-sunburst"
TEST_KEY = "unit-test-placeholder"
REQUEST_ID = "req_mock_123"
PROMPT = "A portrait of a fictional adult in a garden."
USAGE = {
    "input_tokens": 100,
    "input_tokens_details": {"text_tokens": 20, "image_tokens": 80},
    "output_tokens": 500,
    "output_tokens_details": {"text_tokens": 0, "image_tokens": 500},
    "total_tokens": 600,
}


def cloud_settings(tmp_path: Path, **overrides: Any) -> Settings:
    return settings_for(
        tmp_path,
        **{
            "openai_image_enabled": True,
            "openai_image_live_testing_enabled": True,
            "openai_image_api_key": TEST_KEY,
            **overrides,
        },
    )


def install_mock(monkeypatch: pytest.MonkeyPatch, handler: Any) -> None:
    monkeypatch.setattr(
        registry,
        "OpenAIImageProvider",
        partial(OpenAIImageProvider, transport=httpx.MockTransport(handler)),
    )


def unexpected_request(request: httpx.Request) -> httpx.Response:
    pytest.fail(f"Unexpected external request to {request.url.path}")


def ok(*images: bytes, **metadata: Any) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "created": 1,
            "data": [{"b64_json": base64.b64encode(image).decode()} for image in images],
            **metadata,
        },
        headers={"x-request-id": REQUEST_ID},
    )


def submit(api: TestClient, **fields: Any) -> dict[str, Any]:
    response = api.post(f"{BASE}/jobs", json={"provider": "openai", "prompt": PROMPT, **fields})
    assert response.status_code == 202, response.text
    return finish(api, response.json()["job_id"])


def upload(api: TestClient, format: str) -> str:
    response = api.post(
        f"{BASE}/references",
        content=raster(format),
        headers={"content-type": "application/octet-stream"},
    )
    assert response.status_code == 201
    return response.json()["asset_id"]


def test_offline_discovery_settings_and_secret_exclusion(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_mock(monkeypatch, unexpected_request)
    monkeypatch.setenv("CHATTERBOX_OPENAI_IMAGE_ALLOWED_MODELS", SUNBURST)
    monkeypatch.setenv("CHATTERBOX_OPENAI_IMAGE_MODEL", SUNBURST)
    settings = cloud_settings(tmp_path)
    assert TEST_KEY not in repr(settings)
    assert "openai_image_api_key" not in settings.model_dump()
    with TestClient(create_app(settings)) as api:
        providers = api.get(f"{BASE}/providers").json()
        assert [provider["id"] for provider in providers] == ["fake", "openai"]
        assert providers[1]["default_model"] == SUNBURST
        (model,) = api.get(f"{BASE}/providers/openai/models").json()
        assert model["access_verified"] is False
        caps = model["capabilities"]
        assert caps["multiple_references"] and caps["max_references"] == 2
        assert caps["cancellation"] and not caps["remote_cancellation"] and not caps["progress"]
        assert caps["requires_reference_authorization"] and caps["input_fidelities"] == []
        assert caps["output_formats"] == ["png", "jpeg", "webp"]
        assert caps["max_dimension"] == 2048
        for path in ("/health", "/api/v1/info", "/openapi.json", f"{BASE}/providers"):
            assert TEST_KEY not in api.get(path).text
        assert (
            api.post(
                f"{BASE}/jobs", json={"provider": "openai", "model": FLARE, "prompt": PROMPT}
            ).status_code
            == 404
        )


@pytest.mark.parametrize("production", [False, True])
def test_disabled_or_production_provider(
    production: bool, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_mock(monkeypatch, unexpected_request)
    settings = cloud_settings(
        tmp_path,
        environment="production" if production else "development",
        openai_image_enabled=production,
    )
    assert [item.id for item in registry.build_registry(settings).list()] == ["fake"]
    with TestClient(create_app(settings)) as api:
        assert api.get("/health").status_code == 200
        assert api.get(f"{BASE}/providers/openai/models").status_code == 404
        assert (
            api.post(f"{BASE}/jobs", json={"provider": "openai", "prompt": PROMPT}).status_code
            == 404
        )


@pytest.mark.parametrize(
    ("key", "live", "code"),
    [
        (None, True, "missing_credentials"),
        ("", True, "missing_credentials"),
        (TEST_KEY, False, "live_disabled"),
        ("bad\nkey", True, "invalid_credentials"),
    ],
)
def test_local_transport_gates(
    key: str | None, live: bool, code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_mock(monkeypatch, unexpected_request)
    with TestClient(
        create_app(
            cloud_settings(
                tmp_path,
                openai_image_api_key=key,
                openai_image_live_testing_enabled=live,
                image_provider="openai",
            )
        )
    ) as api:
        assert api.get("/health").status_code == 200
        result = submit(api)
        assert result["job"]["error"]["error"]["code"] == f"image_provider_{code}"
        assert result["outputs"] == []
        fake = submit(api, provider="fake")
        assert fake["job"]["state"] == "succeeded"


@pytest.mark.parametrize(
    "settings",
    [
        {"seed": 42},
        {"inference_steps": 5},
        {"guidance_scale": 2},
        {"input_fidelity": "high"},
        {"output_format": "svg"},
        {"output_format": "gif"},
        {"width": 1000, "height": 1024},
        {"width": 512, "height": 512},
        {"width": 2048, "height": 512},
        {"width": 2176, "height": 1024},
        {"image_count": 2},
        {"size": "auto", "width": 1024},
    ],
)
def test_capability_rejections_happen_before_request(
    settings: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_mock(monkeypatch, unexpected_request)
    with TestClient(create_app(cloud_settings(tmp_path))) as api:
        response = api.post(
            f"{BASE}/jobs", json={"provider": "openai", "prompt": PROMPT, "settings": settings}
        )
        assert response.status_code == 422
        assert (
            api.post(
                f"{BASE}/jobs",
                json={"provider": "openai", "prompt": PROMPT, "negative_prompt": "blur"},
            ).status_code
            == 422
        )


@pytest.mark.parametrize(
    ("model", "quality", "format", "size"),
    [
        (FLARE, "low", "png", "1024x1024"),
        (SUNBURST, "xhigh", "jpeg", "1536x864"),
        (FLARE, "max", "webp", "auto"),
    ],
)
def test_generation_mapping_and_discovery_verification(
    model: str,
    quality: str,
    format: str,
    size: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    dimensions = (1024, 1024) if size == "auto" else tuple(map(int, size.split("x")))
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.method == "POST"
        assert str(request.url) == "https://api.openai.com/v1/images/generations"
        assert request.headers["authorization"] == f"Bearer {TEST_KEY}"
        assert json.loads(request.content) == {
            "model": model,
            "prompt": PROMPT,
            "n": 1,
            "size": size,
            "quality": quality,
            "output_format": format,
        }
        return ok(
            raster(format.upper(), dimensions),
            usage=USAGE,
            model=model,
            quality=quality,
            output_format=format,
            size=f"{dimensions[0]}x{dimensions[1]}",
            safety_identifier=TEST_KEY,
        )

    install_mock(monkeypatch, handler)
    with TestClient(create_app(cloud_settings(tmp_path))) as api:
        job_settings = (
            {}
            if (model, quality, format, size) == (FLARE, "low", "png", "1024x1024")
            else {
                "quality": quality,
                "output_format": format,
                **(
                    {"size": "auto"}
                    if size == "auto"
                    else {"width": dimensions[0], "height": dimensions[1]}
                ),
            }
        )
        result = submit(api, settings=job_settings, **({"model": model} if job_settings else {}))
        assert result["job"]["state"] == "succeeded", result
        assert result["job"]["progress"] is None
        metrics = result["metadata"]["provider_metrics"]
        assert metrics["usage"]["total_tokens"] == 600
        assert metrics["usage"]["image_output_tokens"] == 500
        assert metrics["estimated_cost_usd"] == pytest.approx(0.01574)
        assert metrics["request_id"] == REQUEST_ID and metrics["request_duration_ms"] >= 0
        assert metrics["reported_size"] == f"{dimensions[0]}x{dimensions[1]}"
        assert (
            metrics["reported_output_format"] == format and metrics["reported_quality"] == quality
        )
        assert result["metadata"]["model_version"] == model
        assert TEST_KEY not in json.dumps(result)
        (output,) = result["outputs"]
        assert (output["width"], output["height"]) == dimensions and not output["synthetic"]
        response = api.get(f"{BASE}/assets/{output['asset_id']}")
        assert response.status_code == 200 and response.headers["content-type"] == f"image/{format}"
        models = api.get(f"{BASE}/providers/openai/models").json()
        assert {item["id"] for item in models if item["access_verified"]} == {model}
    assert len(calls) == 1


@pytest.mark.parametrize("count", [1, 2])
def test_ordered_multipart_edits(
    count: int, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = []

    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/images/edits"
        assert request.headers["content-type"].startswith("multipart/form-data; boundary=")
        body = request.content
        assert body.count(b'name="image[]"') == count
        assert b'name="size"\r\n\r\n1024x1024' in body
        assert b'name="n"\r\n\r\n1' in body
        assert b'name="quality"\r\n\r\nlow' in body
        assert b'name="model"\r\n\r\ngpt-image-2.6-flare' in body
        assert b"input_fidelity" not in body and b"reference_authorization" not in body
        offsets = [body.index(data) for data in expected]
        assert offsets == sorted(offsets)
        return ok(raster(size=(1024, 1024)))

    install_mock(monkeypatch, handler)
    with TestClient(create_app(cloud_settings(tmp_path))) as api:
        ids = [upload(api, format) for format in ("JPEG", "PNG")[:count]]
        expected.extend(api.get(f"{BASE}/assets/{asset_id}").content for asset_id in ids)
        payload = {"provider": "openai", "prompt": PROMPT, "reference_asset_ids": ids}
        assert api.post(f"{BASE}/jobs", json=payload).status_code == 422
        assert (
            api.post(
                f"{BASE}/jobs",
                json={**payload, "reference_asset_ids": ["https://example.org/person.png"]},
            ).status_code
            == 422
        )
        result = submit(
            api, reference_asset_ids=ids, reference_authorization="fictional", mode="image_to_image"
        )
        assert result["job"]["state"] == "succeeded", result
        assert [item["asset_id"] for item in result["metadata"]["references"]] == ids
        assert result["metadata"]["provider_metrics"]["usage"] is None
        assert result["metadata"]["provider_metrics"]["estimated_cost_usd"] is None


@pytest.mark.parametrize(
    ("status", "upstream_code", "normalized"),
    [
        (401, None, "invalid_credentials"),
        (403, None, "model_access"),
        (400, "organization_verification_required", "model_access"),
        (404, "model_not_found", "model_access"),
        (429, "rate_limit_exceeded", "rate_limited"),
        (429, "insufficient_quota", "quota"),
        (402, None, "quota"),
        (400, "billing_hard_limit_reached", "quota"),
        (400, "content_policy_violation", "content_policy"),
        (400, "unsupported_value", "unsupported_settings"),
        (400, "invalid_request_error", "invalid_settings"),
        (504, None, "timeout"),
        (409, "request_cancelled", "cancelled"),
        (503, None, "failed"),
    ],
)
def test_provider_errors_are_redacted_and_never_retried(
    status: int,
    upstream_code: str | None,
    normalized: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(
            status,
            json={"error": {"code": upstream_code, "message": f"sensitive: {TEST_KEY} {PROMPT}"}},
            headers={"x-request-id": REQUEST_ID},
        )

    install_mock(monkeypatch, handler)
    with TestClient(create_app(cloud_settings(tmp_path))) as api:
        result = submit(api)
        assert result["job"]["state"] == "failed" and result["outputs"] == []
        error = result["job"]["error"]["error"]
        assert error["code"] == f"image_provider_{normalized}"
        assert error["details"]["provider_request_id"] == REQUEST_ID
        assert TEST_KEY not in json.dumps(result) and PROMPT not in error["message"]
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("kind", "code"),
    [
        ("network", "image_provider_network"),
        ("connect-timeout", "image_provider_timeout"),
        ("generation-timeout", "image_provider_timeout"),
        ("job-timeout", "image_job_timeout"),
        ("cancelled", "image_job_cancelled"),
    ],
)
def test_transport_failures_and_local_cancellation_do_not_retry(
    kind: str,
    code: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    started = Event()
    interrupted = Event()
    calls = []

    async def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        started.set()
        if kind == "network":
            raise httpx.ConnectError(TEST_KEY, request=request)
        if kind == "connect-timeout":
            raise httpx.ConnectTimeout(TEST_KEY, request=request)
        try:
            await asyncio.sleep(20)
        finally:
            interrupted.set()
        pytest.fail("The request was not interrupted")

    install_mock(monkeypatch, handler)
    settings = cloud_settings(
        tmp_path,
        openai_image_generation_timeout_seconds=0.05 if kind == "generation-timeout" else 5,
        image_job_timeout_seconds=0.05 if kind == "job-timeout" else 5,
    )
    with TestClient(create_app(settings)) as api:
        response = api.post(f"{BASE}/jobs", json={"provider": "openai", "prompt": PROMPT})
        assert response.status_code == 202
        job_id = response.json()["job_id"]
        assert started.wait(2)
        if kind == "cancelled":
            running = api.get(f"{BASE}/jobs/{job_id}").json()
            assert running["state"] == "running" and running["progress"] is None
            assert api.post(f"{BASE}/jobs/{job_id}/cancel").json()["cancellation_requested"]
        result = finish(api, job_id)
        assert result["job"]["state"] == ("cancelled" if kind == "cancelled" else "failed")
        assert result["job"]["error"]["error"]["code"] == code
        assert result["outputs"] == [] and TEST_KEY not in json.dumps(result)
        if kind in ("generation-timeout", "job-timeout", "cancelled"):
            assert interrupted.is_set()
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("response", "code"),
    [
        ("not json", "image_provider_invalid_response"),
        ({"data": []}, "image_provider_invalid_response"),
        ({"data": [{"url": "https://example.org/image.png"}]}, "image_provider_invalid_response"),
        ({"data": [{"b64_json": "invalid base64!"}]}, "image_provider_invalid_image"),
        ("oversized base64", "image_provider_invalid_image"),
        ("oversized response", "image_provider_invalid_response"),
    ],
)
def test_invalid_or_oversized_api_responses(
    response: Any,
    code: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if response == "oversized base64":
            return ok(b"x" * 4097)
        if response == "oversized response":
            return httpx.Response(200, content=b"x" * 100_000)
        return httpx.Response(200, json=response)

    install_mock(monkeypatch, handler)
    with TestClient(create_app(cloud_settings(tmp_path, image_max_storage_bytes=4096))) as api:
        result = submit(api)
        assert result["job"]["error"]["error"]["code"] == code
        assert result["outputs"] == []
        assert not any(
            model["access_verified"] for model in api.get(f"{BASE}/providers/openai/models").json()
        )


@pytest.mark.parametrize(
    "invalid", [b"not an image", raster("JPEG", (1024, 1024)), raster(size=(1024, 1056))]
)
def test_storage_rejects_invalid_batch_and_preserves_usage(
    invalid: bytes,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_mock(monkeypatch, lambda request: ok(raster(size=(1024, 1024)), invalid, usage=USAGE))
    with TestClient(create_app(cloud_settings(tmp_path, openai_image_max_images=2))) as api:
        result = submit(api, settings={"image_count": 2})
        assert result["job"]["state"] == "failed" and result["outputs"] == []
        assert result["job"]["error"]["error"]["details"]["provider_request_id"] == REQUEST_ID
        assert result["metadata"]["provider_metrics"]["usage"]["total_tokens"] == 600
    assert not list((tmp_path / "media").iterdir())


def test_unknown_or_unapproved_model_configuration_is_explicit(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="model allowlist"):
        registry.build_registry(cloud_settings(tmp_path, openai_image_model="gpt-unknown"))


def test_reference_limit_and_developer_authorization(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        assert request.url.path == "/v1/images/edits"
        return ok(raster(size=(1024, 1024)))

    install_mock(monkeypatch, handler)
    with TestClient(create_app(cloud_settings(tmp_path, openai_image_max_references=1))) as api:
        first, second = upload(api, "PNG"), upload(api, "WEBP")
        result = submit(
            api, reference_asset_ids=[first], reference_authorization="authorized_personal"
        )
        assert result["job"]["state"] == "succeeded"
        payload = {
            "provider": "openai",
            "prompt": PROMPT,
            "reference_asset_ids": [first, second],
            "reference_authorization": "fictional",
        }
        assert api.post(f"{BASE}/jobs", json=payload).status_code == 422
    assert len(calls) == 1


@pytest.mark.parametrize(
    ("usage", "estimate"),
    [
        ({"output_tokens": 500}, None),
        (
            {"input_tokens_details": {"text_tokens": 20, "image_tokens": 0}, "output_tokens": 500},
            0.0151,
        ),
        ({**USAGE, "total_tokens": 0}, None),
    ],
)
def test_cost_requires_sufficient_consistent_usage(
    usage: dict[str, Any], estimate: float | None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    install_mock(monkeypatch, lambda request: ok(raster(size=(1024, 1024)), usage=usage))
    with TestClient(create_app(cloud_settings(tmp_path))) as api:
        reported = submit(api)["metadata"]["provider_metrics"]
    assert reported["usage"]["output_tokens"] == 500
    if estimate is None:
        assert reported["estimated_cost_usd"] is None
    else:
        assert reported["estimated_cost_usd"] == pytest.approx(estimate)


def test_cli_edits_download_and_export(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/images/edits"
        assert b'name="quality"\r\n\r\nmedium' in request.content
        assert b'name="output_format"\r\n\r\nwebp' in request.content
        assert b'name="size"\r\n\r\n1536x864' in request.content
        return ok(raster("WEBP", (1536, 864)), usage=USAGE)

    install_mock(monkeypatch, handler)
    monkeypatch.chdir(tmp_path)
    cli_client = httpx.Client
    with TestClient(create_app(cloud_settings(tmp_path, log_level="WARNING"))) as api:

        def forward(request: httpx.Request) -> httpx.Response:
            return api.request(
                request.method, request.url.path, headers=request.headers, content=request.read()
            )

        monkeypatch.setattr(
            httpx, "Client", partial(cli_client, transport=httpx.MockTransport(forward))
        )

        def cli(*args: str) -> dict[str, Any]:
            assert cli_main(list(args)) == 0
            return json.loads(capsys.readouterr().out)

        reference = tmp_path / "fictional-reference.png"
        reference.write_bytes(raster())
        asset_id = cli("upload", str(reference))["asset_id"]
        result = cli(
            "submit",
            "--provider",
            "openai",
            "--model",
            SUNBURST,
            "--scenario",
            "environment",
            "--mode",
            "image_to_image",
            "--reference",
            asset_id,
            "--reference-authorization",
            "fictional",
            "--width",
            "1536",
            "--height",
            "864",
            "--quality",
            "medium",
            "--output-format",
            "webp",
            "--wait",
        )
        output_id = result["outputs"][0]["asset_id"]
        downloaded = Path(cli("download", output_id)["download"])
        assert downloaded.suffix == ".webp" and downloaded.read_bytes().startswith(b"RIFF")
        export = Path(cli("export", result["job"]["job_id"], "generation.json")["export"])
        record = export.read_text(encoding="utf-8")
        assert TEST_KEY not in record
        assert json.loads(record)["metadata"]["provider_metrics"]["estimated_cost_usd"] > 0


def test_shutdown_interrupts_pending_cloud_request(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, interrupted = Event(), Event()

    async def handler(request: httpx.Request) -> httpx.Response:
        started.set()
        try:
            await asyncio.Future()
        finally:
            interrupted.set()
        pytest.fail("The request was not interrupted")

    install_mock(monkeypatch, handler)
    with TestClient(create_app(cloud_settings(tmp_path))) as api:
        assert (
            api.post(f"{BASE}/jobs", json={"provider": "openai", "prompt": PROMPT}).status_code
            == 202
        )
        assert started.wait(2)
    assert interrupted.is_set()
