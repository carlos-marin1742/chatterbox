"""Local development endpoints for image jobs and assets."""

from collections.abc import Awaitable, Callable
from typing import Annotated
from uuid import uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import ValidationError

from app.core.exceptions import AppError
from app.schemas.common import ErrorResponse
from app.schemas.images import (
    AssetId,
    ImageGenerationRequest,
    ImageGenerationResult,
    ImageModelInfo,
    ImageProviderInfo,
    JobStatus,
    ProviderId,
    StoredMedia,
)
from app.services.images.engine import ImageEngine
from app.services.images.jobs import ImageJobManager
from app.services.images.storage import ASSET_ID, FORMATS, LocalMediaStorage

PREFIX = "/playground/images"
VERSIONED_PREFIX = f"/api/v1{PREFIX}"
REQUEST_ID = "X-Request-ID"
UPLOAD_TYPES = (*FORMATS.values(), "application/octet-stream")
ERRORS = {code: {"model": ErrorResponse} for code in (404, 422, 500)}

router = APIRouter(prefix=PREFIX, tags=["image playground"])


async def image_response_headers(
    request: Request, call_next: Callable[[Request], Awaitable[Response]]
) -> Response:
    path = request.url.path
    if path != VERSIONED_PREFIX and not path.startswith(VERSIONED_PREFIX + "/"):
        return await call_next(request)
    try:
        request.state.image_request_id = ASSET_ID.validate_python(request.headers.get(REQUEST_ID))
    except ValidationError:
        request.state.image_request_id = str(uuid4())
    response = await call_next(request)
    response.headers[REQUEST_ID] = request.state.image_request_id
    response.headers["Cache-Control"] = "no-store"
    return response


def get_engine(request: Request) -> ImageEngine:
    return request.app.state.image_engine


def get_jobs(request: Request) -> ImageJobManager:
    return request.app.state.image_jobs


def get_storage(request: Request) -> LocalMediaStorage:
    return request.app.state.image_storage


EngineDep = Annotated[ImageEngine, Depends(get_engine)]
JobsDep = Annotated[ImageJobManager, Depends(get_jobs)]
StorageDep = Annotated[LocalMediaStorage, Depends(get_storage)]


class ImageContentTypeError(AppError):
    status_code = 415
    code = "invalid_image_content_type"


def _content_type(request: Request) -> str:
    return request.headers.get("content-type", "").partition(";")[0].strip().lower()


async def require_json(request: Request) -> None:
    media_type = _content_type(request)
    if media_type != "application/json" and not (
        media_type.startswith("application/") and media_type.endswith("+json")
    ):
        raise ImageContentTypeError("Image generation submissions require a JSON content type.")


@router.get("/providers")
async def providers(engine: EngineDep) -> list[ImageProviderInfo]:
    return engine.list_providers()


@router.get("/providers/{provider}/models", responses=ERRORS)
async def models(provider: ProviderId, engine: EngineDep) -> list[ImageModelInfo]:
    return await engine.list_models(provider)


@router.post(
    "/jobs",
    status_code=202,
    dependencies=[Depends(require_json)],
    responses={
        **ERRORS,
        **{code: {"model": ErrorResponse} for code in (415, 429, 503)},
        202: {
            "headers": {
                "Location": {"schema": {"type": "string"}},
                REQUEST_ID: {"schema": {"type": "string", "format": "uuid"}},
            },
            "content": {
                "application/json": {
                    "example": {
                        "job_id": "dcbb73ce-7af1-4f6a-8f76-ca2fd9add01f",
                        "request_id": "cdcd1a7a-7e91-4baf-9848-5fafcb493fc1",
                        "state": "queued",
                        "created_at": "2026-12-09T18:00:00Z",
                        "started_at": None,
                        "finished_at": None,
                        "progress": None,
                        "cancellation_requested": False,
                        "error": None,
                    }
                }
            },
        },
    },
)
async def submit_job(
    body: ImageGenerationRequest,
    request: Request,
    response: Response,
    engine: EngineDep,
    jobs: JobsDep,
) -> JobStatus:
    prepared = await engine.prepare(body)
    status = jobs.submit(prepared, request.state.image_request_id)
    response.headers["Location"] = f"{VERSIONED_PREFIX}/jobs/{status.job_id}"
    return status


@router.get("/jobs/{job_id}", responses=ERRORS)
async def job_status(job_id: AssetId, jobs: JobsDep) -> JobStatus:
    return jobs.status(job_id)


@router.get("/jobs/{job_id}/result", responses={**ERRORS, 409: {"model": ErrorResponse}})
async def job_result(job_id: AssetId, jobs: JobsDep) -> ImageGenerationResult:
    return jobs.result(job_id)


@router.post("/jobs/{job_id}/cancel", responses=ERRORS)
async def cancel_job(job_id: AssetId, jobs: JobsDep) -> JobStatus:
    return jobs.cancel(job_id)


@router.post(
    "/references",
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in UPLOAD_TYPES
            },
        }
    },
    responses={**ERRORS, **{code: {"model": ErrorResponse} for code in (413, 415, 507)}},
)
async def upload_reference(
    request: Request, response: Response, storage: StorageDep
) -> StoredMedia:
    if _content_type(request) not in UPLOAD_TYPES:
        raise ImageContentTypeError("Upload raw PNG, JPEG, or WebP image bytes.")
    media = await storage.upload(request.stream())
    response.headers["Location"] = f"{VERSIONED_PREFIX}/assets/{media.asset_id}"
    return media


@router.get(
    "/assets/{asset_id}",
    response_class=Response,
    responses={
        **ERRORS,
        200: {
            "content": {
                media_type: {"schema": {"type": "string", "format": "binary"}}
                for media_type in FORMATS.values()
            }
        },
    },
)
async def get_asset(asset_id: AssetId, storage: StorageDep) -> Response:
    media, data = await storage.read(asset_id)
    return Response(
        data,
        media_type=media.media_type,
        headers={
            "X-Content-Type-Options": "nosniff",
            "X-Chatterbox-Synthetic": str(media.synthetic).lower(),
        },
    )


@router.delete("/assets/{asset_id}", status_code=204, responses=ERRORS)
async def delete_asset(asset_id: AssetId, storage: StorageDep) -> Response:
    await storage.delete(asset_id)
    return Response(status_code=204)
