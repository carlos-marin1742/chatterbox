import os
from collections.abc import AsyncIterator, Callable
from io import BytesIO
from pathlib import Path
from time import time
from uuid import uuid4

import pytest
from PIL import Image

from app.core.exceptions import NotFoundError
from app.providers.image.base import ImageProviderRequest, ImageProviderResult
from app.providers.image.fake import FakeImageProvider
from app.providers.image.registry import ImageProviderRegistry
from app.schemas.images import ImageGenerationRequest
from app.services.images.engine import ImageEngine, ImageInputError
from app.services.images.storage import (
    IMAGE_FILE,
    InvalidImageError,
    LocalMediaStorage,
    MediaCapacityError,
    UploadTooLargeError,
)
from tests.test_image_playground import raster, settings_for


async def chunks(data: bytes) -> AsyncIterator[bytes]:
    yield data


async def test_chunked_upload_stops_on_first_chunk_over_limit(tmp_path: Path) -> None:
    storage = LocalMediaStorage(settings_for(tmp_path, image_max_upload_bytes=1))
    await storage.start()

    async def input_stream() -> AsyncIterator[bytes]:
        yield b"a"
        yield b"b"
        pytest.fail("consumed body after crossing upload size limit")

    with pytest.raises(UploadTooLargeError):
        await storage.upload(input_stream())


@pytest.mark.parametrize(
    ("codec", "options"),
    [
        (b"VP8 ", {}),
        (b"VP8L", {"lossless": True}),
        (b"VP8X", {"xmp": b"fixture"}),
    ],
)
async def test_webp_canvas_limit_is_applied_before_decode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, codec: bytes, options: dict[str, object]
) -> None:
    storage = LocalMediaStorage(settings_for(tmp_path, image_max_dimension=128))
    await storage.start()
    with Image.new("RGB", (128, 1), "orange") as image, BytesIO() as buffer:
        image.save(buffer, format="WEBP", **options)
        data = buffer.getvalue()
    assert data[12:16] == codec
    assert (await storage.upload(chunks(data))).width == 128
    with Image.new("RGB", (129, 1), "orange") as image, BytesIO() as buffer:
        image.save(buffer, format="WEBP", **options)
        oversized = buffer.getvalue()

    def unexpected_decode(*args: object, **kwargs: object) -> None:
        pytest.fail("opened WebP before enforcing the configured canvas limit")

    monkeypatch.setattr(Image, "open", unexpected_decode)
    with pytest.raises(InvalidImageError, match="dimensions"):
        await storage.upload(chunks(oversized))


async def test_storage_quota_and_rollback_of_partial_output_batch(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, image_max_stored_assets=2)
    storage = LocalMediaStorage(settings)
    await storage.start()
    reference = await storage.upload(chunks(raster()))
    with pytest.raises(MediaCapacityError):
        await storage.save_outputs((raster(), raster()), str(uuid4()), True, (32, 40))
    await storage.delete(reference.asset_id)
    with pytest.raises(InvalidImageError):
        await storage.save_outputs((raster(), b"bad"), str(uuid4()), True, (32, 40))
    assert list(settings.image_media_dir.iterdir()) == []

    limited = LocalMediaStorage(settings_for(tmp_path, image_max_storage_bytes=32))
    await limited.start()
    with pytest.raises(MediaCapacityError):
        await limited.upload(chunks(raster()))
    assert list(settings.image_media_dir.iterdir()) == []


async def test_retention_restart_and_direct_path_safety(tmp_path: Path) -> None:
    settings = settings_for(tmp_path, image_media_retention_hours=1)
    storage = LocalMediaStorage(settings)
    await storage.start()
    original = await storage.upload(chunks(raster()))
    retained = LocalMediaStorage(settings)
    await retained.start()
    assert (await retained.read(original.asset_id))[0] == original

    path = settings.image_media_dir / original.asset_id
    old = time() - 7200
    os.utime(path, (old, old))
    with pytest.raises(NotFoundError):
        await retained.read(original.asset_id)
    assert not path.exists()

    for invalid_id in ("../elsewhere", str(tmp_path / "outside"), "C:\\Windows\\win.ini"):
        with pytest.raises(NotFoundError):
            await retained.read(invalid_id)
        with pytest.raises(NotFoundError):
            await retained.delete(invalid_id)


async def test_hard_link_cannot_be_read_or_deleted_as_an_asset(tmp_path: Path) -> None:
    settings = settings_for(tmp_path)
    storage = LocalMediaStorage(settings)
    await storage.start()
    asset = await storage.upload(chunks(raster()))
    path = settings.image_media_dir / asset.asset_id / IMAGE_FILE
    outside = tmp_path / "outside.png"
    path.rename(outside)
    os.link(outside, path)
    with pytest.raises(NotFoundError):
        await storage.read(asset.asset_id)
    with pytest.raises(NotFoundError):
        await storage.delete(asset.asset_id)
    assert outside.exists() and path.exists()


async def test_reference_bytes_provenance_and_deletion_before_execution(tmp_path: Path) -> None:
    class ReferenceTestProvider(FakeImageProvider):
        info = FakeImageProvider.info.model_copy(
            update={
                "capabilities": FakeImageProvider.info.capabilities.model_copy(
                    update={
                        "reference_conditioning": True,
                    }
                ),
            }
        )

        async def generate(
            self, request: ImageProviderRequest, report_progress: Callable[[float], None]
        ) -> ImageProviderResult:
            assert request.references[0].metadata.sha256 == reference.sha256
            assert request.references[0].data == (await storage.read(reference.asset_id))[1]
            return await super().generate(request, report_progress)

    settings = settings_for(tmp_path, image_fake_delay_seconds=0)
    storage = LocalMediaStorage(settings)
    await storage.start()
    reference = await storage.upload(chunks(raster()))
    engine = ImageEngine(settings, ImageProviderRegistry([ReferenceTestProvider(0)]), storage)
    request = ImageGenerationRequest(
        prompt="A fictional adult.", reference_asset_ids=(reference.asset_id,)
    )
    prepared = await engine.prepare(request)
    assert prepared.references[0].sha256 == reference.sha256
    report = await engine.generate(prepared, lambda value: None)
    output = await storage.save_outputs(report.images, str(uuid4()), True, prepared.dimensions)
    with pytest.raises(ImageInputError, match="uploaded reference"):
        await engine.prepare(
            request.model_copy(
                update={
                    "reference_asset_ids": (output[0].asset_id,),
                }
            )
        )
    await storage.delete(reference.asset_id)
    with pytest.raises(NotFoundError):
        await engine.generate(prepared, lambda value: None)
