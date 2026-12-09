"""Synthetic PNG patterns for testing image workflows without inference."""

import asyncio
from collections.abc import Callable
from hashlib import sha256
from io import BytesIO

from anyio import to_thread
from PIL import Image, ImageDraw, ImageFont

from app.providers.image.base import ImageProviderError, ImageProviderRequest, ImageProviderResult
from app.schemas.images import ImageModelInfo, ImageProviderInfo, ProviderCapabilities, WorkflowInfo

PATTERN_MODEL = "fake-pattern"
ERROR_MODEL = "fake-error"
VERSION = "1"


def _render(width: int, height: int, key: bytes) -> bytes:
    colors = [tuple(key[index : index + 3]) for index in range(0, 30, 3)]
    font = ImageFont.load_default_imagefont()
    with Image.new("RGB", (width, height)) as image, BytesIO() as output:
        draw = ImageDraw.Draw(image)
        for column in range(10):
            left = column * width // 10
            right = (column + 1) * width // 10 - 1
            draw.rectangle((left, 0, right, height - 1), fill=colors[column])
        middle_x, middle_y = width // 2, height // 2
        draw.rectangle((0, middle_y - 20, width - 1, middle_y + 20), fill="black")
        for top, text in ((middle_y - 16, "SYNTHETIC"), (middle_y + 2, "TEST ARTIFACT")):
            left, _, right, _ = draw.textbbox((0, 0), text, font=font)
            draw.text((middle_x - (right - left) // 2, top), text, fill="white", font=font)
        image.save(output, format="PNG")
        return output.getvalue()


class FakeImageProvider:
    info = ImageProviderInfo(
        id="fake",
        description="Deterministic, visibly labeled synthetic PNG test artifacts.",
        synthetic=True,
        default_model=PATTERN_MODEL,
        capabilities=ProviderCapabilities(
            text_to_image=True,
            seed=True,
            dimensions=True,
            max_images=8,
            progress=True,
            cancellation=True,
        ),
    )

    def __init__(self, delay_seconds: float) -> None:
        self._delay = delay_seconds

    async def list_models(self) -> list[ImageModelInfo]:
        return [
            ImageModelInfo(
                id=model,
                version=VERSION,
                description=description,
                capabilities=self.info.capabilities,
            )
            for model, description in (
                (PATTERN_MODEL, "Colored synthetic test pattern with an embedded label."),
                (ERROR_MODEL, "Deliberately fails after reporting progress."),
            )
        ]

    async def generate(
        self, request: ImageProviderRequest, report_progress: Callable[[float], None]
    ) -> ImageProviderResult:
        generation = request.generation
        settings = generation.settings
        width, height = settings.width, settings.height
        if width is None or height is None:
            raise ImageProviderError("The synthetic provider requires resolved dimensions.")
        for step in range(1, 5):
            await asyncio.sleep(self._delay / 4)
            report_progress(step / 5)
            if step == 1 and generation.model == ERROR_MODEL:
                raise ImageProviderError("Simulated image provider failure.")
        seed = settings.seed if settings.seed is not None else 0
        prompt_digest = sha256(generation.prompt.encode("utf-8")).digest()
        images = []
        for index in range(settings.image_count):
            key = sha256(prompt_digest + seed.to_bytes(4, "big") + bytes([index])).digest()
            render = asyncio.create_task(to_thread.run_sync(_render, width, height, key))
            try:
                images.append(await asyncio.shield(render))
            except asyncio.CancelledError:
                await render
                raise
        report_progress(1)
        return ImageProviderResult(
            images=tuple(images),
            effective_seed=seed,
            model_version=VERSION,
            workflow=WorkflowInfo(id="synthetic-test-pattern", version=VERSION),
        )
