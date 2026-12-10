"""Single-event-loop image queue with bounded work and in-memory job history."""

import asyncio
import logging
from collections import deque
from dataclasses import dataclass
from datetime import UTC, datetime
from time import perf_counter
from uuid import uuid4

from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.providers.image.base import ImageProviderError, ImageProviderResult
from app.schemas.images import (
    GenerationMetadata,
    ImageGenerationResult,
    JobState,
    JobStatus,
    ProgressEvent,
    ProviderMetrics,
    StoredMedia,
)
from app.services.images.benchmark import measure_generation
from app.services.images.engine import ImageEngine, PreparedImage
from app.services.images.storage import InvalidImageError, MediaStorage

logger = logging.getLogger(__name__)
TERMINAL_STATES = frozenset({JobState.SUCCEEDED, JobState.FAILED, JobState.CANCELLED})


class ImageQueueFullError(AppError):
    status_code = 429
    code = "image_queue_full"


class ImageQueueClosedError(AppError):
    status_code = 503
    code = "image_queue_closed"


class ImageJobPendingError(AppError):
    status_code = 409
    code = "image_job_pending"


class ImageJobTimeoutError(AppError):
    code = "image_job_timeout"


class ImageJobCancelledError(AppError):
    code = "image_job_cancelled"


@dataclass(slots=True)
class _Job:
    prepared: PreparedImage
    status: JobStatus
    submitted: float
    started: float | None = None
    generation_ended: float | None = None
    finished: float | None = None
    operation: asyncio.Task[ImageProviderResult] | None = None
    provider_result: ImageProviderResult | None = None
    outputs: tuple[StoredMedia, ...] = ()


class ImageJobManager:
    def __init__(self, settings: Settings, engine: ImageEngine, storage: MediaStorage) -> None:
        self._engine = engine
        self._storage = storage
        self._max_queued = settings.image_max_queued_jobs
        self._max_concurrent = settings.image_max_concurrent_jobs
        self._max_finished = settings.image_max_finished_jobs
        self._timeout = settings.image_job_timeout_seconds
        self._jobs: dict[str, _Job] = {}
        self._queue: deque[str] = deque()
        self._active: dict[str, asyncio.Task[None]] = {}
        self._history: deque[str] = deque()
        self._closed = False

    def submit(self, prepared: PreparedImage, request_id: str) -> JobStatus:
        if self._closed:
            raise ImageQueueClosedError("The image job manager is shutting down.")
        if len(self._active) >= self._max_concurrent and len(self._queue) >= self._max_queued:
            raise ImageQueueFullError("The image generation queue is full.")
        status = JobStatus(
            job_id=str(uuid4()),
            request_id=request_id,
            state=JobState.QUEUED,
            created_at=datetime.now(UTC),
        )
        self._jobs[status.job_id] = _Job(prepared, status, perf_counter())
        self._queue.append(status.job_id)
        self._dispatch()
        return status

    def _get(self, job_id: str) -> _Job:
        try:
            return self._jobs[job_id]
        except KeyError:
            raise NotFoundError("Image job was not found.") from None

    def status(self, job_id: str) -> JobStatus:
        return self._get(job_id).status

    def result(self, job_id: str) -> ImageGenerationResult:
        job = self._get(job_id)
        if job.finished is None:
            raise ImageJobPendingError("The image generation job is still in progress.")
        prepared, report = job.prepared, job.provider_result
        metadata = GenerationMetadata(
            request=prepared.request,
            references=prepared.references,
            synthetic=prepared.provider.info.synthetic,
            model_version=(report.model_version if report else None) or prepared.model_version,
            workflow=report.workflow if report else None,
            effective_seed=report.effective_seed if report else None,
            measured=measure_generation(
                job.submitted, job.started, job.generation_ended, job.finished
            ),
            provider_metrics=report.metrics if report else ProviderMetrics(),
        )
        return ImageGenerationResult(job=job.status, metadata=metadata, outputs=job.outputs)

    def cancel(self, job_id: str) -> JobStatus:
        job = self._get(job_id)
        if job.status.state in TERMINAL_STATES or job.status.cancellation_requested:
            return job.status
        job.status = job.status.model_copy(update={"cancellation_requested": True})
        if job.status.state == JobState.QUEUED:
            if job_id in self._queue:
                self._queue.remove(job_id)
            self._finish(job, JobState.CANCELLED, ImageJobCancelledError("Image job cancelled."))
        elif job.operation is not None and job.prepared.capabilities.cancellation:
            job.operation.cancel()
        return job.status

    async def close(self) -> None:
        self._closed = True
        for job_id in (*self._active, *self._queue):
            if job_id in self._jobs:
                self.cancel(job_id)
        await asyncio.gather(*self._active.values())

    def _dispatch(self) -> None:
        while not self._closed and self._queue and len(self._active) < self._max_concurrent:
            job_id = self._queue.popleft()
            self._active[job_id] = asyncio.create_task(self._run(self._jobs[job_id]))

    def _progress(self, job: _Job, fraction: float) -> None:
        last = job.status.progress
        if (
            job.prepared.capabilities.progress
            and job.status.state == JobState.RUNNING
            and not job.status.cancellation_requested
            and 0 <= fraction <= 1
            and (last is None or fraction > last.fraction)
        ):
            job.status = job.status.model_copy(
                update={"progress": ProgressEvent(fraction=fraction, at=datetime.now(UTC))}
            )

    def _finish(self, job: _Job, state: JobState, error: AppError | None = None) -> None:
        job.finished = perf_counter()
        job.status = job.status.model_copy(
            update={
                "state": state,
                "finished_at": datetime.now(UTC),
                "error": error.as_response() if error else None,
            }
        )
        job_id = job.status.job_id
        self._history.append(job_id)
        if len(self._history) > self._max_finished:
            del self._jobs[self._history.popleft()]

    async def _run(self, job: _Job) -> None:
        try:
            if job.status.state == JobState.QUEUED:
                await self._execute(job)
        finally:
            del self._active[job.status.job_id]
            self._dispatch()

    async def _execute(self, job: _Job) -> None:
        job.started = perf_counter()
        job.status = job.status.model_copy(
            update={"state": JobState.RUNNING, "started_at": datetime.now(UTC)}
        )
        self._progress(job, 0)
        error = None
        try:
            job.operation = asyncio.create_task(
                self._engine.generate(job.prepared, lambda value: self._progress(job, value))
            )
            try:
                async with asyncio.timeout(self._timeout):
                    report = await job.operation
            finally:
                job.operation = None
                job.generation_ended = perf_counter()

            # Keep usage even if local validation, persistence or cancellation discards the batch.
            job.provider_result = ImageProviderResult(
                images=(),
                effective_seed=report.effective_seed,
                model_version=report.model_version,
                workflow=report.workflow,
                metrics=report.metrics,
            )
            if not job.status.cancellation_requested:
                output_format = job.prepared.request.settings.output_format
                try:
                    job.outputs = await self._storage.save_outputs(
                        report.images,
                        job.status.job_id,
                        job.prepared.provider.info.synthetic,
                        job.prepared.dimensions,
                        expected_media_type=f"image/{output_format}" if output_format else None,
                    )
                except InvalidImageError:
                    raise ImageProviderError(
                        "The image provider returned invalid outputs.",
                        details=(
                            {"provider_request_id": report.metrics.request_id}
                            if report.metrics.request_id
                            else None
                        ),
                    ) from None
        except TimeoutError:
            error = ImageJobTimeoutError("Image generation exceeded the configured timeout.")
        except asyncio.CancelledError:
            if not job.status.cancellation_requested:
                error = ImageProviderError("Image generation was interrupted.")
        except AppError as exc:
            error = exc
        except Exception:
            logger.error("Unexpected image generation error", extra={"job_id": job.status.job_id})
            error = ImageProviderError("Image generation failed unexpectedly.")

        if job.status.cancellation_requested:
            try:
                if job.outputs:
                    await self._storage.delete_outputs(job.outputs)
            except AppError as exc:
                self._finish(job, JobState.FAILED, exc)
            else:
                self._finish(
                    job, JobState.CANCELLED, ImageJobCancelledError("Image job cancelled.")
                )
            finally:
                job.outputs = ()
        elif error is not None:
            self._finish(job, JobState.FAILED, error)
        else:
            self._progress(job, 1)
            self._finish(job, JobState.SUCCEEDED)
