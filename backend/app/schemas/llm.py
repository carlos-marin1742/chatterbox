"""Provider-independent input and result types shared by the LLM engine and playground."""

from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from app.schemas.common import ErrorResponse

ProviderId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=128)]
ModelId = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=256)]
Prompt = Annotated[str, StringConstraints(min_length=1, max_length=32_000)]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class GenerationOption(StrEnum):
    TEMPERATURE = "temperature"
    TOP_P = "top_p"
    TOP_K = "top_k"
    MAX_OUTPUT_TOKENS = "max_output_tokens"
    CONTEXT_WINDOW = "context_window"
    REPEAT_PENALTY = "repeat_penalty"
    SEED = "seed"


class GenerationSettings(InputModel):
    model_config = ConfigDict(strict=True, allow_inf_nan=False)

    temperature: float | None = Field(default=None, ge=0, le=2)
    top_p: float | None = Field(default=None, gt=0, le=1)
    top_k: int | None = Field(default=None, ge=0, le=1_000)
    max_output_tokens: int = Field(default=512, ge=1, le=8_192)
    context_window: int | None = Field(default=None, ge=1, le=262_144)
    repeat_penalty: float | None = Field(default=None, gt=0, le=4)
    seed: int | None = Field(default=None, ge=0, le=2_147_483_647)

    def options(self) -> dict[str, int | float]:
        return self.model_dump(exclude_none=True)


class ChatMessage(InputModel):
    role: Literal["user", "assistant"]
    content: Prompt

    @field_validator("content")
    @classmethod
    def _require_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message content must contain non-whitespace text.")
        return value


class ConversationInput(InputModel):
    system_prompt: Prompt | None = None
    messages: list[ChatMessage] = Field(min_length=1, max_length=256)

    @field_validator("messages")
    @classmethod
    def _require_final_user_turn(cls, value: list[ChatMessage]) -> list[ChatMessage]:
        if value[-1].role != "user":
            raise ValueError("The last message must be a user turn.")
        return value


class ModelTarget(InputModel):
    provider: ProviderId | None = None
    model: ModelId


CHAT_INPUT_EXAMPLE = {
    "system_prompt": "You are Mira, a fictional adult botanist with a dry sense of humor.",
    "messages": [
        {"role": "user", "content": "We met at the greenhouse."},
        {"role": "assistant", "content": "I remember. The orchids were showing off."},
        {"role": "user", "content": "Where should we meet next?"},
    ],
    "settings": {"max_output_tokens": 150},
}
CHAT_REQUEST_EXAMPLE = {**CHAT_INPUT_EXAMPLE, "provider": "fake", "model": "fake-echo"}


class ChatRequest(ConversationInput):
    model_config = ConfigDict(json_schema_extra={"examples": [CHAT_REQUEST_EXAMPLE]})

    provider: ProviderId | None = None
    model: ModelId | None = None
    settings: GenerationSettings = Field(default_factory=GenerationSettings)


class CompareRequest(ConversationInput):
    model_config = ConfigDict(
        json_schema_extra={
            "examples": [
                {
                    **CHAT_INPUT_EXAMPLE,
                    "targets": [
                        {"provider": "fake", "model": "fake-echo"},
                        {"provider": "fake", "model": "fake-brief"},
                    ],
                }
            ]
        }
    )

    targets: list[ModelTarget] = Field(min_length=2, max_length=8)
    settings: GenerationSettings = Field(default_factory=GenerationSettings)


class ProviderInfo(BaseModel):
    id: ProviderId
    description: str
    generation_options: list[GenerationOption]


class ModelInfo(BaseModel):
    id: ModelId


class ProviderMetrics(BaseModel):
    prompt_tokens: int | None = None
    generated_tokens: int | None = None
    total_duration_ms: float | None = None
    model_loading_ms: float | None = None
    prompt_evaluation_ms: float | None = None
    generation_ms: float | None = None
    tokens_per_second: float | None = None


class MeasuredMetrics(BaseModel):
    total_latency_ms: float | None = None
    time_to_first_content_token_ms: float | None = None


class ExecutionResult(BaseModel):
    provider: ProviderId
    model: ModelId
    content: str | None = None
    finish_reason: str | None = None
    measured: MeasuredMetrics = Field(default_factory=MeasuredMetrics)
    reported: ProviderMetrics = Field(default_factory=ProviderMetrics)


class BenchmarkResult(ExecutionResult):
    error: ErrorResponse | None = None


class CompareResponse(BaseModel):
    results: list[BenchmarkResult]


class StreamStart(BaseModel):
    provider: ProviderId
    model: ModelId


class StreamDelta(BaseModel):
    content: str


class EvaluationScenario(ConversationInput):
    id: ProviderId
    version: int = Field(ge=1)
    title: str
    system_prompt: Prompt
    criteria: list[str] = Field(min_length=1)
