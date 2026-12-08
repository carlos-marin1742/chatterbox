"""Ollama's native text chat and installed-model API."""

from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager

import httpx
from anyio import CancelScope
from pydantic import AliasChoices, BaseModel, ConfigDict, Field, ValidationError

from app.providers.llm.base import (
    InterruptedStreamError,
    LLMRequest,
    ModelNotFoundError,
    ProviderChunk,
    ProviderCompletion,
    ProviderDelta,
    ProviderError,
    ProviderFinished,
    ProviderTimeoutError,
    ProviderUnavailableError,
)
from app.schemas.llm import GenerationOption, ModelId, ModelInfo, ProviderInfo, ProviderMetrics

OPTION_NAMES = {
    GenerationOption.TEMPERATURE: "temperature",
    GenerationOption.TOP_P: "top_p",
    GenerationOption.TOP_K: "top_k",
    GenerationOption.MAX_OUTPUT_TOKENS: "num_predict",
    GenerationOption.CONTEXT_WINDOW: "num_ctx",
    GenerationOption.REPEAT_PENALTY: "repeat_penalty",
    GenerationOption.SEED: "seed",
}


class _InstalledModel(BaseModel):
    id: ModelId = Field(validation_alias=AliasChoices("model", "name"))


class _InstalledModels(BaseModel):
    models: list[_InstalledModel]


class _Message(BaseModel):
    content: str


class _Frame(BaseModel):
    model_config = ConfigDict(strict=True)

    error: str | None = None
    message: _Message | None = None
    done: bool = False
    done_reason: str | None = None
    prompt_eval_count: int | None = Field(default=None, ge=0)
    eval_count: int | None = Field(default=None, ge=0)
    total_duration: int | None = Field(default=None, ge=0)
    load_duration: int | None = Field(default=None, ge=0)
    prompt_eval_duration: int | None = Field(default=None, ge=0)
    eval_duration: int | None = Field(default=None, ge=0)


def _milliseconds(nanoseconds: int | None) -> float | None:
    return nanoseconds / 1_000_000 if nanoseconds is not None else None


def _metrics(frame: _Frame) -> ProviderMetrics:
    tokens_per_second = None
    if frame.eval_count is not None and frame.eval_duration:
        tokens_per_second = frame.eval_count * 1_000_000_000 / frame.eval_duration
    return ProviderMetrics(
        prompt_tokens=frame.prompt_eval_count,
        generated_tokens=frame.eval_count,
        total_duration_ms=_milliseconds(frame.total_duration),
        model_loading_ms=_milliseconds(frame.load_duration),
        prompt_evaluation_ms=_milliseconds(frame.prompt_eval_duration),
        generation_ms=_milliseconds(frame.eval_duration),
        tokens_per_second=tokens_per_second,
    )


def _parse_frame(data: str | bytes) -> _Frame:
    try:
        frame = _Frame.model_validate_json(data)
    except ValidationError:
        raise ProviderError("Ollama returned an invalid chat response.") from None
    if frame.error is not None:
        raise ProviderError("Ollama reported an inference error.")
    if not frame.done and frame.message is None:
        raise ProviderError("Ollama returned an invalid chat response.")
    return frame


class OllamaProvider:
    info = ProviderInfo(
        id="ollama",
        description="Native Ollama chat and installed-model discovery.",
        generation_options=list(OPTION_NAMES),
    )

    def __init__(
        self,
        base_url: str,
        connect_timeout: float,
        read_timeout: float,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url
        self._timeout = httpx.Timeout(read_timeout, connect=connect_timeout)
        self._transport = transport

    @asynccontextmanager
    async def _client(self, *, streaming: bool = False) -> AsyncIterator[httpx.AsyncClient]:
        client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
            trust_env=False,
            transport=self._transport,
        )
        try:
            yield client
        except httpx.TimeoutException:
            raise ProviderTimeoutError(
                "Ollama did not respond within the configured timeout."
            ) from None
        except httpx.ConnectError:
            raise ProviderUnavailableError("Chatterbox could not connect to Ollama.") from None
        except (httpx.ReadError, httpx.RemoteProtocolError):
            if streaming:
                raise InterruptedStreamError(
                    "Ollama closed the connection before completion."
                ) from None
            raise ProviderError("Ollama closed the connection before responding.") from None
        except httpx.HTTPError:
            raise ProviderError("The request to Ollama failed.") from None
        finally:
            with CancelScope(shield=True):
                await client.aclose()

    @staticmethod
    def _check_status(response: httpx.Response, *, chat: bool = False) -> None:
        if response.is_success:
            return
        if chat and response.status_code == 404:
            raise ModelNotFoundError("Ollama model was not found.") from None
        raise ProviderError("Ollama returned an unsuccessful response.")

    async def list_models(self) -> list[ModelInfo]:
        async with self._client() as client:
            response = await client.get("/api/tags")
            self._check_status(response)
        try:
            installed = _InstalledModels.model_validate_json(response.content)
            return [ModelInfo(id=model.id) for model in installed.models]
        except ValidationError:
            raise ProviderError("Ollama returned an invalid model list.") from None

    @staticmethod
    def _payload(request: LLMRequest, *, stream: bool) -> dict[str, object]:
        conversation = request.conversation
        messages = [message.model_dump() for message in conversation.messages]
        if conversation.system_prompt is not None:
            messages.insert(0, {"role": "system", "content": conversation.system_prompt})
        return {
            "model": request.model,
            "messages": messages,
            "options": {
                OPTION_NAMES[GenerationOption(name)]: value
                for name, value in request.settings.options().items()
            },
            "stream": stream,
        }

    async def complete(self, request: LLMRequest) -> ProviderCompletion:
        async with self._client() as client:
            response = await client.post("/api/chat", json=self._payload(request, stream=False))
            self._check_status(response, chat=True)
        frame = _parse_frame(response.content)
        if not frame.done or frame.message is None:
            raise ProviderError("Ollama returned an incomplete chat response.")
        return ProviderCompletion(frame.message.content, frame.done_reason, _metrics(frame))

    async def stream(self, request: LLMRequest) -> AsyncGenerator[ProviderChunk, None]:
        async with self._client(streaming=True) as client:
            upstream = client.build_request(
                "POST", "/api/chat", json=self._payload(request, stream=True)
            )
            response = await client.send(upstream, stream=True)
            try:
                self._check_status(response, chat=True)
                async for line in response.aiter_lines():
                    if not line.strip():
                        continue
                    frame = _parse_frame(line)
                    if frame.message is not None and frame.message.content:
                        yield ProviderDelta(frame.message.content)
                    if frame.done:
                        yield ProviderFinished(frame.done_reason, _metrics(frame))
                        return
                raise InterruptedStreamError("Ollama ended the stream before its completion frame.")
            finally:
                with CancelScope(shield=True):
                    await response.aclose()
