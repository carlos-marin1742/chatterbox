"""Validated development image requests, results, and discovery models."""

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.schemas.common import ErrorResponse

ProviderId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_-]{0,63}$")]
ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
Prompt = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
AssetId = Annotated[
    str,
    StringConstraints(
        pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
    ),
]
Dimension = Annotated[int, Field(strict=True, ge=128, le=4096)]
Seed = Annotated[int, Field(strict=True, ge=0, le=2**32 - 1)]
Score = Annotated[int, Field(strict=True, ge=1, le=5)]
ImageQuality = Literal["auto", "low", "medium", "high", "xhigh", "max"]
ImageFormat = Literal["png", "jpeg", "webp", "gif", "svg"]
InputFidelity = Literal["low", "high"]
ReferenceAuthorization = Literal["fictional", "authorized_personal"]
TokenCount = Annotated[int, Field(strict=True, ge=0)]


class GenerationMode(StrEnum):
    TEXT_TO_IMAGE = "text_to_image"
    IMAGE_TO_IMAGE = "image_to_image"


class GenerationSettings(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    width: Dimension | None = None
    height: Dimension | None = None
    seed: Seed | None = None
    inference_steps: Annotated[int, Field(strict=True, ge=1, le=150)] | None = None
    guidance_scale: Annotated[float, Field(strict=True, ge=0, le=30)] | None = None
    image_count: Annotated[int, Field(strict=True, ge=1, le=8)] = 1
    size: Literal["auto"] | None = None
    quality: ImageQuality | None = None
    output_format: ImageFormat | None = None
    input_fidelity: InputFidelity | None = None


class ScenarioReference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fixture_id: Label
    fixture_version: Annotated[int, Field(strict=True, ge=1)]
    scenario_id: Label


class ImageGenerationRequest(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        json_schema_extra={
            "examples": [
                {
                    "provider": "fake",
                    "model": "fake-pattern",
                    "prompt": "Portrait of a fictional adult botanist in soft window light.",
                    "settings": {"width": 512, "height": 512, "seed": 42},
                    "character_label": "mira-solis",
                }
            ]
        },
    )

    provider: ProviderId | None = None
    model: ModelId | None = None
    mode: GenerationMode = GenerationMode.TEXT_TO_IMAGE
    prompt: Prompt
    negative_prompt: Prompt | None = None
    settings: GenerationSettings = Field(default_factory=GenerationSettings)
    reference_asset_ids: Annotated[tuple[AssetId, ...], Field(max_length=4)] = ()
    reference_authorization: ReferenceAuthorization | None = None
    character_label: Label | None = None
    evaluation_scenario: ScenarioReference | None = None

    @model_validator(mode="after")
    def validate_references(self) -> "ImageGenerationRequest":
        if len(set(self.reference_asset_ids)) != len(self.reference_asset_ids):
            raise ValueError("Reference asset IDs must be unique.")
        if self.mode == GenerationMode.IMAGE_TO_IMAGE and not self.reference_asset_ids:
            raise ValueError("Image-to-image requires a reference asset.")
        if self.reference_authorization is not None and not self.reference_asset_ids:
            raise ValueError("Reference authorization requires reference asset IDs.")
        if self.settings.size == "auto" and (
            self.settings.width is not None or self.settings.height is not None
        ):
            raise ValueError("Automatic size cannot be combined with width or height.")
        return self


class ProviderCapabilities(BaseModel):
    text_to_image: bool = False
    image_to_image: bool = False
    reference_conditioning: bool = False
    multiple_references: bool = False
    max_references: Annotated[int, Field(ge=0, le=4)] | None = None
    requires_reference_authorization: bool = False
    negative_prompt: bool = False
    seed: bool = False
    dimensions: bool = False
    min_dimension: Dimension = 128
    max_dimension: Dimension = 4096
    dimension_step: Annotated[int, Field(ge=1)] = 1
    default_width: Dimension = 512
    default_height: Dimension = 512
    auto_size: bool = False
    min_pixels: int | None = None
    max_pixels: int | None = None
    max_aspect_ratio: int | None = None
    qualities: tuple[ImageQuality, ...] = ()
    default_quality: ImageQuality | None = None
    output_formats: tuple[ImageFormat, ...] = ()
    default_output_format: ImageFormat | None = None
    input_fidelities: tuple[InputFidelity, ...] = ()
    inference_steps: bool = False
    guidance_scale: bool = False
    max_images: Annotated[int, Field(ge=1, le=8)] = 1
    progress: bool = False
    cancellation: bool = False
    remote_cancellation: bool = False


class ImageProviderInfo(BaseModel):
    id: ProviderId
    description: str
    synthetic: bool
    default_model: ModelId | None = None
    capabilities: ProviderCapabilities


class ImageModelInfo(BaseModel):
    id: ModelId
    version: str | None = None
    description: str
    capabilities: ProviderCapabilities
    access_verified: bool | None = None


class ReferenceImageMetadata(BaseModel):
    asset_id: AssetId
    width: Annotated[int, Field(ge=1, le=4096)]
    height: Annotated[int, Field(ge=1, le=4096)]
    media_type: Literal["image/png", "image/jpeg", "image/webp"]
    size_bytes: Annotated[int, Field(gt=0)]
    sha256: Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
    created_at: datetime


class StoredMedia(ReferenceImageMetadata):
    kind: Literal["reference", "generated"]
    synthetic: bool = False
    job_id: AssetId | None = None


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ProgressEvent(BaseModel):
    fraction: Annotated[float, Field(ge=0, le=1)]
    at: datetime


class JobStatus(BaseModel):
    job_id: AssetId
    request_id: AssetId
    state: JobState
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None
    progress: ProgressEvent | None = None
    cancellation_requested: bool = False
    error: ErrorResponse | None = None


class ImageTokenUsage(BaseModel):
    input_tokens: TokenCount | None = None
    text_input_tokens: TokenCount | None = None
    image_input_tokens: TokenCount | None = None
    output_tokens: TokenCount | None = None
    text_output_tokens: TokenCount | None = None
    image_output_tokens: TokenCount | None = None
    total_tokens: TokenCount | None = None


class ProviderMetrics(BaseModel):
    generation_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    peak_gpu_memory_bytes: Annotated[int, Field(ge=0)] | None = None
    request_id: str | None = None
    request_duration_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None
    reported_quality: ImageQuality | None = None
    reported_size: str | None = None
    reported_output_format: ImageFormat | None = None
    usage: ImageTokenUsage | None = None
    estimated_cost_usd: Annotated[float, Field(ge=0, allow_inf_nan=False)] | None = None


class WorkflowInfo(BaseModel):
    id: Label
    version: Label | None = None


class EvaluationMetadata(BaseModel):
    scenario: ScenarioReference
    job_id: AssetId
    asset_ids: Annotated[tuple[AssetId, ...], Field(min_length=1, max_length=8)]
    scores: "ManualImageScores"
    observations: Prompt


class ManualImageScores(BaseModel):
    model_config = ConfigDict(extra="forbid")

    facial_identity_consistency: Score | None = None
    physical_characteristic_consistency: Score | None = None
    prompt_adherence: Score | None = None
    image_realism: Score | None = None
    visual_artifacts: Score | None = None
    anatomy: Score | None = None
    composition: Score | None = None
    lighting: Score | None = None
    overall_visual_quality: Score | None = None


class GenerationTimings(BaseModel):
    queue_duration_ms: Annotated[float, Field(ge=0)]
    generation_duration_ms: Annotated[float, Field(ge=0)] | None = None
    total_duration_ms: Annotated[float, Field(ge=0)]


class GenerationMetadata(BaseModel):
    request: ImageGenerationRequest
    references: tuple[ReferenceImageMetadata, ...] = ()
    synthetic: bool
    model_version: str | None = None
    workflow: WorkflowInfo | None = None
    effective_seed: Seed | None = None
    measured: GenerationTimings
    provider_metrics: ProviderMetrics = Field(default_factory=ProviderMetrics)


class ImageGenerationResult(BaseModel):
    job: JobStatus
    metadata: GenerationMetadata
    outputs: tuple[StoredMedia, ...] = ()
