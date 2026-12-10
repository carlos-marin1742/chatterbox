"""Private filesystem storage for bounded, decoded raster images."""

import stat
import struct
from collections.abc import AsyncIterable, Callable
from datetime import UTC, datetime
from hashlib import sha256
from io import BytesIO
from os import stat_result
from os.path import abspath
from pathlib import Path
from threading import Lock
from time import time
from typing import Literal, Protocol
from uuid import uuid4

from anyio import to_thread
from PIL import Image, ImageOps
from pydantic import TypeAdapter, ValidationError

from app.core.config import Settings
from app.core.exceptions import AppError, NotFoundError
from app.schemas.images import AssetId, StoredMedia

FORMATS = {"PNG": "image/png", "JPEG": "image/jpeg", "WEBP": "image/webp"}
ASSET_ID = TypeAdapter(AssetId)
IMAGE_FILE = "image"
METADATA_FILE = "metadata.json"
MAX_METADATA_BYTES = 4096


class InvalidImageError(AppError):
    status_code = 422
    code = "invalid_image"


class UploadTooLargeError(AppError):
    status_code = 413
    code = "image_upload_too_large"


class MediaCapacityError(AppError):
    status_code = 507
    code = "image_storage_full"


class MediaStorageError(AppError):
    status_code = 500
    code = "image_storage_error"


class MediaStorage(Protocol):
    async def describe(self, asset_id: str) -> StoredMedia: ...

    async def read(self, asset_id: str) -> tuple[StoredMedia, bytes]: ...

    async def save_outputs(
        self,
        images: tuple[bytes, ...],
        job_id: str,
        synthetic: bool,
        dimensions: tuple[int, int] | None,
        *,
        expected_media_type: str | None = None,
    ) -> tuple[StoredMedia, ...]: ...

    async def delete_outputs(self, outputs: tuple[StoredMedia, ...]) -> None: ...


def _asset_not_found() -> NotFoundError:
    return NotFoundError("Image asset was not found.")


def _check_dimensions(size: tuple[int, int], maximum: int) -> None:
    if max(size) > maximum or min(size) < 1:
        raise InvalidImageError("Image dimensions fall outside the configured limit.")


def _webp_canvas(data: bytes) -> tuple[int, int]:
    """Read the first WebP chunk before libwebp allocates its canvas."""
    chunk = data[12:16]
    if chunk == b"VP8X" and len(data) >= 30:
        if data[20] & 0x02:
            raise InvalidImageError("Animated images are unsupported.")
        return int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1
    if chunk == b"VP8L" and len(data) >= 25 and data[20] == 0x2F:
        size = int.from_bytes(data[21:25], "little")
        return (size & 0x3FFF) + 1, ((size >> 14) & 0x3FFF) + 1
    if chunk == b"VP8 " and len(data) >= 30 and data[23:26] == b"\x9d\x01\x2a":
        width, height = struct.unpack_from("<HH", data, 26)
        return width & 0x3FFF, height & 0x3FFF
    raise InvalidImageError("Send a valid WebP image.")


def _valid_id(value: str) -> bool:
    try:
        ASSET_ID.validate_python(value)
    except ValidationError:
        return False
    return True


def _filesystem_entry(path: Path, *, directory: bool = False) -> stat_result | None:
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return None
    windows_reparse = getattr(entry, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    correct_type = stat.S_ISDIR(entry.st_mode) if directory else stat.S_ISREG(entry.st_mode)
    if windows_reparse or not correct_type or (not directory and entry.st_nlink != 1):
        return None
    return entry


class LocalMediaStorage:
    """A single process owns a dedicated directory and serializes filesystem operations."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._root = Path(abspath(settings.image_media_dir))
        self._lock = Lock()

    async def start(self) -> None:
        await self._run(self._initialize)

    def _initialize(self) -> None:
        if self._root.resolve() != self._root:
            raise MediaStorageError("The image storage directory cannot traverse a link.")
        self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        for directory in (self._root, *self._root.parents):
            if _filesystem_entry(directory, directory=True) is None:
                raise MediaStorageError("The image storage directory is unavailable.")
        self._inventory()

    async def upload(self, chunks: AsyncIterable[bytes]) -> StoredMedia:
        data = bytearray()
        async for chunk in chunks:
            if len(data) + len(chunk) > self._settings.image_max_upload_bytes:
                raise UploadTooLargeError("Reference image exceeds the upload byte limit.")
            data.extend(chunk)
        return (await self._run(self._save, (bytes(data),), "reference", None, False, None))[0]

    async def describe(self, asset_id: str) -> StoredMedia:
        return await self._run(self._describe, asset_id)

    async def read(self, asset_id: str) -> tuple[StoredMedia, bytes]:
        return await self._run(self._read, asset_id)

    async def save_outputs(
        self,
        images: tuple[bytes, ...],
        job_id: str,
        synthetic: bool,
        dimensions: tuple[int, int] | None,
        *,
        expected_media_type: str | None = None,
    ) -> tuple[StoredMedia, ...]:
        return await self._run(
            self._save, images, "generated", job_id, synthetic, dimensions, expected_media_type
        )

    async def delete(self, asset_id: str) -> None:
        await self._run(self._delete, asset_id)

    async def delete_outputs(self, outputs: tuple[StoredMedia, ...]) -> None:
        def remove_outputs() -> None:
            for output in outputs:
                self._remove(self._path(output.asset_id))

        await self._run(remove_outputs)

    async def _run[T, **P](self, operation: Callable[P, T], *args: P.args, **kwargs: P.kwargs) -> T:
        def run_locked() -> T:
            try:
                with self._lock:
                    if (
                        operation != self._initialize
                        and _filesystem_entry(self._root, directory=True) is None
                    ):
                        raise MediaStorageError("The image storage directory is unavailable.")
                    return operation(*args, **kwargs)
            except OSError:
                raise MediaStorageError("Could not access local image storage.") from None

        return await to_thread.run_sync(run_locked)

    def _path(self, asset_id: str) -> Path:
        if not _valid_id(asset_id):
            raise _asset_not_found()
        return self._root / asset_id

    def _inventory(self) -> tuple[int, int]:
        assets, size_bytes = 0, 0
        retention = self._settings.image_media_retention_hours
        cutoff = time() - retention * 3600
        for path in self._root.iterdir():
            entry = _filesystem_entry(path, directory=True) if _valid_id(path.name) else None
            if entry is None:
                continue
            if retention and entry.st_mtime <= cutoff and self._remove(path):
                continue
            assets += 1
            for name in (IMAGE_FILE, METADATA_FILE):
                file = _filesystem_entry(path / name)
                if file is not None:
                    size_bytes += file.st_size
        return assets, size_bytes

    def _describe(self, asset_id: str) -> StoredMedia:
        path = self._path(asset_id)
        self._inventory()
        if _filesystem_entry(path, directory=True) is None:
            raise _asset_not_found()
        manifest = path / METADATA_FILE
        record = _filesystem_entry(manifest)
        blob = _filesystem_entry(path / IMAGE_FILE)
        if record is None or record.st_size > MAX_METADATA_BYTES or blob is None:
            raise _asset_not_found()
        try:
            metadata = StoredMedia.model_validate_json(manifest.read_bytes())
        except ValidationError:
            raise _asset_not_found() from None
        if metadata.asset_id != asset_id or metadata.size_bytes != blob.st_size:
            raise _asset_not_found()
        if metadata.size_bytes > self._settings.image_max_storage_bytes:
            raise _asset_not_found()
        return metadata

    def _read(self, asset_id: str) -> tuple[StoredMedia, bytes]:
        metadata = self._describe(asset_id)
        with (self._path(asset_id) / IMAGE_FILE).open("rb") as image:
            data = image.read(metadata.size_bytes + 1)
        if len(data) != metadata.size_bytes or sha256(data).hexdigest() != metadata.sha256:
            raise _asset_not_found()
        return metadata, data

    def _delete(self, asset_id: str) -> None:
        self._inventory()
        if not self._remove(self._path(asset_id)):
            raise _asset_not_found()

    def _remove(self, path: Path) -> bool:
        if _filesystem_entry(path, directory=True) is None:
            return False
        files = tuple(path.iterdir())
        if any(
            file.name not in (IMAGE_FILE, METADATA_FILE) or _filesystem_entry(file) is None
            for file in files
        ):
            return False
        for file in files:
            file.unlink()
        path.rmdir()
        return True

    def _normalize(self, data: bytes) -> tuple[bytes, str, int, int]:
        maximum = self._settings.image_max_dimension
        if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            _check_dimensions(_webp_canvas(data), maximum)
        try:
            with Image.open(BytesIO(data), formats=tuple(FORMATS)) as image:
                _check_dimensions(image.size, maximum)
                if getattr(image, "n_frames", 1) != 1 or getattr(image, "is_animated", False):
                    raise InvalidImageError("Animated images are unsupported.")
                image.verify()
            with Image.open(BytesIO(data), formats=tuple(FORMATS)) as image, BytesIO() as output:
                image_format = image.format
                if image_format not in FORMATS:
                    raise InvalidImageError("Send a valid PNG, JPEG, or WebP image.")
                image.load()
                with ImageOps.exif_transpose(image) as oriented:
                    alpha = "A" in oriented.getbands() or "transparency" in oriented.info
                    mode = "RGBA" if alpha and image_format != "JPEG" else "RGB"
                    with oriented.convert(mode) as clean:
                        clean.info.clear()
                        if image_format == "WEBP":
                            clean.save(output, format=image_format, lossless=True)
                        else:
                            clean.save(output, format=image_format)
                    return output.getvalue(), FORMATS[image_format], oriented.width, oriented.height
        except (
            OSError,
            ValueError,
            SyntaxError,
            EOFError,
            OverflowError,
            TypeError,
            struct.error,
            Image.DecompressionBombError,
        ):
            raise InvalidImageError("Send a valid PNG, JPEG, or WebP image.") from None

    def _save(
        self,
        images: tuple[bytes, ...],
        kind: Literal["reference", "generated"],
        job_id: str | None,
        synthetic: bool,
        dimensions: tuple[int, int] | None,
        expected_media_type: str | None = None,
    ) -> tuple[StoredMedia, ...]:
        count, used = self._inventory()
        if count + len(images) > self._settings.image_max_stored_assets:
            raise MediaCapacityError("Local image storage has reached its asset limit.")
        created: list[Path] = []
        assets: list[StoredMedia] = []
        try:
            for image in images:
                if kind == "generated" and len(image) > self._settings.image_max_storage_bytes:
                    raise MediaCapacityError("An output exceeds the local image storage limit.")
                data, media_type, width, height = self._normalize(image)
                if dimensions is not None and (width, height) != dimensions:
                    raise InvalidImageError("Provider output dimensions differ from the request.")
                if expected_media_type is not None and media_type != expected_media_type:
                    raise InvalidImageError("Provider output format differs from the request.")
                metadata = StoredMedia(
                    asset_id=str(uuid4()),
                    kind=kind,
                    job_id=job_id,
                    synthetic=synthetic,
                    media_type=media_type,
                    width=width,
                    height=height,
                    size_bytes=len(data),
                    sha256=sha256(data).hexdigest(),
                    created_at=datetime.now(UTC),
                )
                manifest = metadata.model_dump_json().encode("utf-8")
                used += len(data) + len(manifest)
                if used > self._settings.image_max_storage_bytes:
                    raise MediaCapacityError("Local image storage has reached its byte limit.")
                directory = self._path(metadata.asset_id)
                directory.mkdir(mode=0o700)
                created.append(directory)
                for filename, content in ((IMAGE_FILE, data), (METADATA_FILE, manifest)):
                    with (directory / filename).open("xb") as file:
                        file.write(content)
                assets.append(metadata)
        except (AppError, OSError):
            for directory in created:
                self._remove(directory)
            raise
        return tuple(assets)
