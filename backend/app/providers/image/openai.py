"""OpenAI Image API adapter for GPT-Image-2.6 still raster jobs."""

import asyncio
import base64
import json
import re
from collections.abc import Callable
from contextlib import suppress
from time import perf_counter
from typing import Any

import httpx
from anyio import to_thread

from app.core.config import Settings
from app.providers.image.base import ImageProviderError, ImageProviderRequest, ImageProviderResult
from app.providers.image.openai_pricing import estimate_cost_usd
from app.schemas.images import (
    ImageModelInfo,
    ImageProviderInfo,
    ImageTokenUsage,
    ProviderCapabilities,
    ProviderMetrics,
)

_API_URL = "https://api.openai.com/v1/images/"
_MODELS = {
    "gpt-image-2.6-flare": "Image generation and editing for fast iteration.",
    "gpt-image-2.6-sunburst": "Image generation and editing for detailed visual work.",
}
_STILL_FORMATS = ("png", "jpeg", "webp")
_QUALITIES = ("auto", "low", "medium", "high", "xhigh", "max")
_SAFE_REQUEST_ID = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,127}")
_SAFE_SIZE = re.compile(r"[1-9][0-9]{0,3}x[1-9][0-9]{0,3}")
_MAX_ERROR_BYTES = 65536


class OpenAIImageError(ImageProviderError):
    def __init__(self, code: str, message: str, request_id: str | None = None) -> None:
        super().__init__(
            message, details={"provider_request_id": request_id} if request_id else None
        )
        self.code = f"image_provider_{code}"


def _invalid_response(request_id: str | None) -> OpenAIImageError:
    return OpenAIImageError("invalid_response", "OpenAI returned an invalid response.", request_id)


def _object(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _json_object(body: bytearray) -> dict[str, Any]:
    try:
        return _object(json.loads(body))
    except (ValueError, RecursionError):
        return {}


def _http_error(status: int, body: bytearray, request_id: str | None) -> OpenAIImageError:
    error = _object(_json_object(body).get("error"))
    code = error.get("code")
    kind = error.get("type")
    if any(
        value in ("content_policy_violation", "moderation_blocked", "image_safety_user_error")
        for value in (code, kind)
    ):
        mapped = "content_policy", "OpenAI rejected the request under its content policy."
    elif status == 402 or any(
        value in ("insufficient_quota", "billing_hard_limit_reached", "billing_not_active")
        for value in (code, kind)
    ):
        mapped = "quota", "OpenAI quota or billing prevents image generation."
    elif status == 401:
        mapped = "invalid_credentials", "OpenAI rejected the image API credentials."
    elif status in (403, 404) or code in ("model_not_found", "organization_verification_required"):
        mapped = "model_access", "The OpenAI project cannot access the requested image model."
    elif status == 429:
        mapped = "rate_limited", "OpenAI rate limited the image request."
    elif status in (408, 504) or code == "request_timeout":
        mapped = "timeout", "The OpenAI image request timed out."
    elif code in ("cancelled", "request_cancelled"):
        mapped = "cancelled", "OpenAI reported that the image request was cancelled."
    elif code in ("unsupported_value", "unsupported_parameter"):
        mapped = "unsupported_settings", "OpenAI does not support a requested image setting."
    elif status in (400, 413, 415, 422):
        mapped = "invalid_settings", "OpenAI rejected the image generation inputs or settings."
    else:
        mapped = "failed", "The OpenAI image service could not complete the request."
    return OpenAIImageError(*mapped, request_id)


async def _read_body(response: httpx.Response, limit: int) -> bytearray:
    body = bytearray()
    async for chunk in response.aiter_bytes():
        if len(body) + len(chunk) > limit:
            raise ValueError("Image API response exceeded its size limit.")
        body.extend(chunk)
    return body


def _usage(value: Any) -> ImageTokenUsage | None:
    usage = _object(value)
    inputs = _object(usage.get("input_tokens_details"))
    outputs = _object(usage.get("output_tokens_details"))
    counts = {
        "text_input_tokens": inputs.get("text_tokens"),
        "image_input_tokens": inputs.get("image_tokens"),
        "text_output_tokens": outputs.get("text_tokens"),
        "image_output_tokens": outputs.get("image_tokens"),
        **{field: usage.get(field) for field in ("input_tokens", "output_tokens", "total_tokens")},
    }
    valid = {
        name: count for name, count in counts.items() if type(count) is int and 0 <= count < 2**63
    }
    return ImageTokenUsage.model_validate(valid) if valid else None


def _images(
    value: Any, count: int, max_image_bytes: int, max_batch_bytes: int, request_id: str | None
) -> tuple[bytes, ...]:
    if not isinstance(value, list) or len(value) != count:
        raise _invalid_response(request_id)
    images = []
    total = 0
    for item in value:
        encoded = _object(item).get("b64_json")
        if not isinstance(encoded, str) or not encoded:
            raise _invalid_response(request_id)
        try:
            if len(encoded) > 4 * ((max_image_bytes + 2) // 3):
                raise ValueError
            data = base64.b64decode(encoded, validate=True)
            total += len(data)
            if not data or len(data) > max_image_bytes or total > max_batch_bytes:
                raise ValueError
        except ValueError:
            raise OpenAIImageError(
                "invalid_image", "OpenAI returned invalid or oversized image data.", request_id
            ) from None
        images.append(data)
    return tuple(images)


class OpenAIImageProvider:
    def __init__(
        self, settings: Settings, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self._settings = settings
        self._transport = transport
        self._models = settings.openai_image_allowed_models
        if (
            settings.openai_image_model not in self._models
            or len(set(self._models)) != len(self._models)
            or any(model not in _MODELS for model in self._models)
        ):
            raise ValueError(
                "Configure a supported OpenAI image model and a unique model allowlist."
            )
        self._verified: set[str] = set()
        self.info = ImageProviderInfo(
            id="openai",
            description="OpenAI Image API for fictional character generation and reference edits.",
            synthetic=False,
            default_model=settings.openai_image_model,
            capabilities=ProviderCapabilities(
                text_to_image=True,
                image_to_image=True,
                reference_conditioning=True,
                multiple_references=settings.openai_image_max_references > 1,
                max_references=settings.openai_image_max_references,
                requires_reference_authorization=True,
                dimensions=True,
                min_dimension=480,
                max_dimension=min(3840, settings.image_max_dimension),
                dimension_step=16,
                default_width=min(1024, settings.image_max_dimension // 16 * 16),
                default_height=min(1024, settings.image_max_dimension // 16 * 16),
                auto_size=True,
                min_pixels=655_360,
                max_pixels=8_294_400,
                max_aspect_ratio=3,
                qualities=_QUALITIES,
                default_quality=settings.openai_image_default_quality,
                output_formats=_STILL_FORMATS,
                default_output_format="png",
                max_images=min(settings.image_max_images, settings.openai_image_max_images),
                cancellation=True,
            ),
        )

    async def list_models(self) -> list[ImageModelInfo]:
        return [
            ImageModelInfo(
                id=model,
                description=_MODELS[model],
                capabilities=self.info.capabilities,
                access_verified=model in self._verified,
            )
            for model in self._models
        ]

    async def generate(
        self, request: ImageProviderRequest, report_progress: Callable[[float], None]
    ) -> ImageProviderResult:
        secret = self._settings.openai_image_api_key
        key = secret.get_secret_value().strip() if secret else ""
        if not key:
            raise OpenAIImageError("missing_credentials", "Configure an OpenAI image API key.")
        if not self._settings.openai_image_live_testing_enabled:
            raise OpenAIImageError("live_disabled", "OpenAI image live testing is disabled.")
        if not re.fullmatch(r"[\x21-\x7e]+", key):
            raise OpenAIImageError("invalid_credentials", "The OpenAI image API key is invalid.")

        generation = request.generation
        model = generation.model
        if model is None or model not in self._models:
            raise OpenAIImageError("model_access", "The OpenAI image model is not configured.")
        settings = generation.settings
        size = settings.size or f"{settings.width}x{settings.height}"
        payload = {
            "model": model,
            "prompt": generation.prompt,
            "n": settings.image_count,
            "size": size,
            "quality": settings.quality,
            "output_format": settings.output_format,
        }
        path = "generations"
        kwargs: dict[str, Any] = {"json": payload}
        if request.references:
            if generation.reference_authorization is None:
                raise OpenAIImageError(
                    "invalid_settings", "External reference transfer requires authorization."
                )
            files = []
            for index, reference in enumerate(request.references, 1):
                if len(reference.data) > self._settings.image_max_upload_bytes:
                    raise OpenAIImageError(
                        "invalid_settings", "A normalized reference exceeds the byte limit."
                    )
                media_type = reference.metadata.media_type
                suffix = media_type.split("/")[1]
                files.append(
                    ("image[]", (f"reference-{index}.{suffix}", reference.data, media_type))
                )
            path = "edits"
            kwargs = {"data": payload, "files": files}

        count = settings.image_count
        storage_limit = self._settings.image_max_storage_bytes
        image_limit = min(32 * 1024**2, storage_limit)
        batch_limit = min(image_limit * count, storage_limit)
        response_limit = 4 * ((batch_limit + 2 * count) // 3) + _MAX_ERROR_BYTES
        body, request_id, duration = await self._call(path, key, response_limit, **kwargs)
        response = await to_thread.run_sync(_json_object, body)
        images = await to_thread.run_sync(
            _images, response.get("data"), count, image_limit, batch_limit, request_id
        )
        self._verified.add(model)
        usage = _usage(response.get("usage"))
        quality, size, output_format = (
            response.get(field) for field in ("quality", "size", "output_format")
        )
        reported_model = response.get("model")
        model_version = None
        if isinstance(reported_model, str) and re.fullmatch(
            rf"{re.escape(model)}(?:-[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}})?", reported_model
        ):
            model_version = reported_model
        return ImageProviderResult(
            images=images,
            model_version=model_version,
            metrics=ProviderMetrics(
                request_id=request_id,
                request_duration_ms=duration,
                reported_quality=quality if quality in _QUALITIES else None,
                reported_size=size
                if isinstance(size, str) and _SAFE_SIZE.fullmatch(size)
                else None,
                reported_output_format=output_format if output_format in _STILL_FORMATS else None,
                usage=usage,
                estimated_cost_usd=(
                    estimate_cost_usd(model, usage)
                    if reported_model is None or model_version is not None
                    else None
                ),
            ),
        )

    async def _call(
        self, path: str, key: str, response_limit: int, **kwargs: Any
    ) -> tuple[bytearray, str | None, float]:
        start = perf_counter()
        request_id = None
        timeout = self._settings.openai_image_generation_timeout_seconds
        try:
            async with (
                asyncio.timeout(timeout),
                httpx.AsyncClient(
                    base_url=_API_URL,
                    timeout=httpx.Timeout(
                        timeout, connect=self._settings.openai_image_connect_timeout_seconds
                    ),
                    headers={"Authorization": f"Bearer {key}", "Accept-Encoding": "identity"},
                    trust_env=False,
                    transport=self._transport,
                ) as client,
                client.stream("POST", path, **kwargs) as response,
            ):
                header = response.headers.get("x-request-id", "")
                if _SAFE_REQUEST_ID.fullmatch(header) and key not in header:
                    request_id = header
                body = await self._read_response(response, response_limit, request_id)
                return body, request_id, (perf_counter() - start) * 1000
        except (httpx.TimeoutException, TimeoutError):
            raise OpenAIImageError(
                "timeout", "The OpenAI image request timed out.", request_id
            ) from None
        except httpx.RequestError:
            raise OpenAIImageError(
                "network", "Could not reach the OpenAI image service.", request_id
            ) from None

    @staticmethod
    async def _read_response(
        response: httpx.Response, limit: int, request_id: str | None
    ) -> bytearray:
        if not response.is_success:
            body = bytearray()
            if response.headers.get("content-encoding", "identity") == "identity":
                with suppress(ValueError):
                    body = await _read_body(response, _MAX_ERROR_BYTES)
            raise _http_error(response.status_code, body, request_id)
        if response.headers.get("content-encoding", "identity") != "identity":
            raise _invalid_response(request_id)
        try:
            return await _read_body(response, limit)
        except ValueError:
            raise OpenAIImageError(
                "invalid_response", "The OpenAI image response exceeded its size limit.", request_id
            ) from None
