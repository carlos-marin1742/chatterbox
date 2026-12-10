import asyncio
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.core.exceptions import NotFoundError
from app.main import create_app
from app.providers.image.base import ImageProviderRequest, ImageProviderResult
from app.providers.image.fake import FakeImageProvider
from app.providers.image.registry import ImageProviderRegistry, build_registry
from app.schemas.images import GenerationSettings, ImageGenerationRequest, JobState, StoredMedia
from app.services.images.engine import ImageEngine, UnsupportedImageSettingError
from app.services.images.jobs import ImageJobManager, ImageJobPendingError, ImageQueueFullError
from app.services.images.storage import LocalMediaStorage
from tests.test_image_playground import BASE, REQUEST, finish, settings_for

IMAGE_REQUEST = ImageGenerationRequest(
    prompt="fictional adult in soft light",
    settings=GenerationSettings(width=128, height=128, seed=15, image_count=2),
)


class GateProvider(FakeImageProvider):
    def __init__(self) -> None:
        super().__init__(0)
        self.started: asyncio.Queue[None] = asyncio.Queue()
        self.release = asyncio.Event()
        self.running = 0
        self.peak = 0

    async def generate(
        self, request: ImageProviderRequest, report_progress: Callable[[float], None]
    ) -> ImageProviderResult:
        self.running += 1
        self.peak = max(self.peak, self.running)
        try:
            report_progress(0.5)
            report_progress(0.2)  # A late progress event must never roll progress back.
            self.started.put_nowait(None)
            await self.release.wait()
            return await super().generate(request, report_progress)
        finally:
            self.running -= 1


class PausedStorage(LocalMediaStorage):
    def __init__(self, tmp_path: Path) -> None:
        super().__init__(settings_for(tmp_path))
        self.outputs: asyncio.Queue[tuple[StoredMedia, ...]] = asyncio.Queue()
        self.release = asyncio.Event()

    async def save_outputs(
        self,
        images: tuple[bytes, ...],
        job_id: str,
        synthetic: bool,
        dimensions: tuple[int, int] | None,
        *,
        expected_media_type: str | None = None,
    ) -> tuple[StoredMedia, ...]:
        outputs = await super().save_outputs(
            images, job_id, synthetic, dimensions, expected_media_type=expected_media_type
        )
        self.outputs.put_nowait(outputs)
        await self.release.wait()
        return outputs


async def wait_for_state(jobs: ImageJobManager, job_id: str, expected: JobState) -> None:
    async with asyncio.timeout(4):
        while jobs.status(job_id).state != expected:  # noqa: ASYNC110 - exercise status polling
            await asyncio.sleep(0.005)


async def test_registry_default_selection_and_fake_determinism(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, image_fake_delay_seconds=0)
    storage = LocalMediaStorage(settings)
    registry = build_registry(settings)
    engine = ImageEngine(settings, registry, storage)
    fake = registry.get("fake")
    with pytest.raises(ValueError, match="Duplicate"):
        ImageProviderRegistry([fake, fake])
    with pytest.raises(NotFoundError):
        registry.get("unregistered")

    first = await engine.prepare(IMAGE_REQUEST)
    equivalent = await engine.prepare(
        ImageGenerationRequest(
            provider="fake",
            model="fake-pattern",
            settings=IMAGE_REQUEST.settings,
            prompt=f"  {IMAGE_REQUEST.prompt}  ",
        )
    )
    progress: list[float] = []
    original = await engine.generate(first, progress.append)
    replay = await engine.generate(equivalent, progress.append)
    assert original == replay
    assert len(original.images) == 2 and original.images[0] != original.images[1]
    assert original.effective_seed == 15 and original.metrics.generation_ms is None
    assert progress[:5] == [0.2, 0.4, 0.6, 0.8, 1.0]
    different_seed = first.request.settings.model_copy(update={"seed": 16})
    different_request = first.request.model_copy(update={"settings": different_seed})
    changed = await engine.generate(replace(first, request=different_request), progress.append)
    assert changed.images != original.images

    class FixedProvider(FakeImageProvider):
        info = FakeImageProvider.info.model_copy(
            update={
                "id": "fixed",
                "capabilities": FakeImageProvider.info.capabilities.model_copy(
                    update={
                        "dimensions": False,
                        "seed": False,
                        "max_images": 1,
                    }
                ),
            }
        )

    fixed_engine = ImageEngine(
        settings_for(tmp_path, image_provider="fixed"),
        ImageProviderRegistry([fake, FixedProvider(0)]),
        storage,
    )
    assert (
        await fixed_engine.prepare(ImageGenerationRequest(prompt="A scene"))
    ).request.provider == ("fixed")
    with pytest.raises(UnsupportedImageSettingError) as rejected:
        await fixed_engine.prepare(IMAGE_REQUEST)
    assert rejected.value.details == {"settings": ["seed", "dimensions"]}
    assert (await fixed_engine.prepare(equivalent.request)).provider is fake


async def test_fifo_limits_and_queued_and_running_cancellation(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, image_max_concurrent_jobs=2, image_max_queued_jobs=1)
    provider = GateProvider()
    storage = LocalMediaStorage(settings)
    await storage.start()
    engine = ImageEngine(settings, ImageProviderRegistry([provider]), storage)
    jobs = ImageJobManager(settings, engine, storage)
    prepared = await engine.prepare(IMAGE_REQUEST)
    try:
        first, second, third = [jobs.submit(prepared, str(uuid4())).job_id for _ in range(3)]
        assert len({first, second, third}) == 3
        await asyncio.wait_for(provider.started.get(), timeout=4)
        await asyncio.wait_for(provider.started.get(), timeout=4)
        assert provider.peak == provider.running == 2
        assert jobs.status(first).progress.fraction == 0.5
        assert jobs.status(third).state == JobState.QUEUED
        with pytest.raises(ImageJobPendingError):
            jobs.result(third)
        with pytest.raises(ImageQueueFullError):
            jobs.submit(prepared, str(uuid4()))

        cancelled = jobs.cancel(third)
        assert cancelled.state == JobState.CANCELLED
        assert jobs.cancel(third) == cancelled
        assert jobs.result(third).metadata.measured.generation_duration_ms is None
        next_job = jobs.submit(prepared, str(uuid4())).job_id
        assert jobs.cancel(first).cancellation_requested
        await wait_for_state(jobs, first, JobState.CANCELLED)
        await asyncio.wait_for(provider.started.get(), timeout=4)
        assert jobs.status(next_job).state == JobState.RUNNING
        assert jobs.result(first).outputs == ()
        provider.release.set()
        await wait_for_state(jobs, next_job, JobState.SUCCEEDED)
        assert jobs.status(second).state in (JobState.RUNNING, JobState.SUCCEEDED)
        assert provider.peak == 2
    finally:
        await jobs.close()


async def test_cancel_during_media_commit_rolls_back_completed_writes(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    storage = PausedStorage(tmp_path)
    await storage.start()
    engine = ImageEngine(settings, build_registry(settings), storage)
    jobs = ImageJobManager(settings, engine, storage)
    try:
        prepared = await engine.prepare(IMAGE_REQUEST)
        job_id = jobs.submit(prepared, str(uuid4())).job_id
        outputs = await asyncio.wait_for(storage.outputs.get(), timeout=4)
        assert len(outputs) == 2
        assert jobs.cancel(job_id).state == JobState.RUNNING
        assert jobs.status(job_id).cancellation_requested
        storage.release.set()
        await wait_for_state(jobs, job_id, JobState.CANCELLED)
        assert jobs.result(job_id).outputs == ()
        for output in outputs:
            with pytest.raises(NotFoundError):
                await storage.read(output.asset_id)
    finally:
        storage.release.set()
        await jobs.close()


def test_shutdown_cancels_work_and_forgets_jobs_on_restart(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, image_fake_delay_seconds=20)
    app = create_app(settings)
    with TestClient(app) as client:
        running = client.post(f"{BASE}/jobs", json=REQUEST).json()["job_id"]
        waiting = client.post(f"{BASE}/jobs", json=REQUEST).json()["job_id"]
        assert client.get(f"{BASE}/jobs/{running}").json()["state"] == "running"
        assert client.get(f"{BASE}/jobs/{waiting}").json()["state"] == "queued"
        assert client.get(f"{BASE}/jobs/{waiting}/result").status_code == 409
        manager = app.state.image_jobs
    assert manager.status(running).state == JobState.CANCELLED
    assert manager.status(waiting).state == JobState.CANCELLED
    assert list(settings.image_media_dir.iterdir()) == []
    with TestClient(app) as client:
        assert client.get(f"{BASE}/jobs/{running}").status_code == 404


def test_queue_overload_timeout_and_finished_record_limit(tmp_path: Path) -> None:
    settings = settings_for(
        tmp_path,
        image_max_queued_jobs=0,
        image_max_finished_jobs=1,
        image_fake_delay_seconds=10,
        image_job_timeout_seconds=0.2,
    )
    with TestClient(create_app(settings)) as client:
        first = client.post(f"{BASE}/jobs", json=REQUEST).json()["job_id"]
        rejected = client.post(f"{BASE}/jobs", json=REQUEST)
        assert rejected.status_code == 429
        assert rejected.json()["error"]["code"] == "image_queue_full"
        result = client.post(f"{BASE}/jobs/{first}/cancel")
        assert result.status_code == 200
        assert finish(client, first)["job"]["state"] == "cancelled"
        second = client.post(f"{BASE}/jobs", json=REQUEST).json()["job_id"]
        failure = finish(client, second)
        assert failure["job"]["error"]["error"]["code"] == "image_job_timeout"
        assert failure["job"]["state"] == "failed"
        assert client.get(f"{BASE}/jobs/{first}").status_code == 404
