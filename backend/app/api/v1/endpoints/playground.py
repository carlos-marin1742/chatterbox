"""Internal provider discovery, chat, streaming and evaluation endpoints."""

from collections.abc import AsyncGenerator
from contextlib import aclosing, suppress
from typing import Annotated

from anyio import CancelScope, create_task_group
from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from starlette.types import Receive, Scope, Send

from app.core.exceptions import AppError
from app.schemas.common import ErrorResponse
from app.schemas.llm import (
    ChatRequest,
    CompareRequest,
    CompareResponse,
    EvaluationScenario,
    ExecutionResult,
    ModelInfo,
    ProviderInfo,
    StreamDelta,
    StreamStart,
)
from app.services.chat.benchmark import compare_models
from app.services.chat.engine import ChatEngine, PreparedChat
from app.services.chat.evaluation import load_scenarios
from app.services.chat.streaming import ChatStream

router = APIRouter(prefix="/playground", tags=["playground"])


def get_engine(request: Request) -> ChatEngine:
    return request.app.state.llm_engine


EngineDep = Annotated[ChatEngine, Depends(get_engine)]
PROVIDER_ERRORS = {
    404: {"model": ErrorResponse},
    422: {"model": ErrorResponse},
    502: {"model": ErrorResponse},
    503: {"model": ErrorResponse},
    504: {"model": ErrorResponse},
}
RESULT_EXAMPLE = {
    "provider": "fake",
    "model": "fake-brief",
    "content": "Fake conversation received.",
    "finish_reason": "stop",
    "measured": {"total_latency_ms": 2.0, "time_to_first_content_token_ms": None},
    "reported": {
        "prompt_tokens": 10,
        "generated_tokens": 3,
        "total_duration_ms": None,
        "model_loading_ms": None,
        "prompt_evaluation_ms": None,
        "generation_ms": None,
        "tokens_per_second": None,
    },
}
STREAM_RESULT_EXAMPLE = {
    **RESULT_EXAMPLE,
    "measured": {"total_latency_ms": 2.0, "time_to_first_content_token_ms": 1.0},
}


class JsonRequiredError(AppError):
    status_code = 415
    code = "json_required"


async def require_json(request: Request) -> None:
    content_type = request.headers.get("content-type", "").partition(";")[0].strip().lower()
    if content_type != "application/json" and not (
        content_type.startswith("application/") and content_type.endswith("+json")
    ):
        raise JsonRequiredError("Playground requests must send a JSON content type.")


def _json_example(example: object) -> dict[str, dict[str, dict[str, object]]]:
    return {"content": {"application/json": {"example": example}}}


@router.get(
    "/providers",
    responses={
        200: _json_example(
            [
                {
                    "id": "fake",
                    "description": "Deterministic test responses with synthetic token counts.",
                    "generation_options": ["max_output_tokens"],
                }
            ]
        )
    },
)
async def providers(engine: EngineDep) -> list[ProviderInfo]:
    return engine.list_providers()


@router.get(
    "/providers/{provider}/models",
    responses={**PROVIDER_ERRORS, 200: _json_example([{"id": "fake-echo"}, {"id": "fake-brief"}])},
)
async def models(provider: str, engine: EngineDep) -> list[ModelInfo]:
    return await engine.list_models(provider)


@router.post(
    "/chat",
    dependencies=[Depends(require_json)],
    responses={
        **PROVIDER_ERRORS,
        415: {"model": ErrorResponse},
        200: _json_example(RESULT_EXAMPLE),
    },
)
async def chat(body: ChatRequest, engine: EngineDep) -> ExecutionResult:
    return await engine.complete(body)


def _sse(event: str, body: BaseModel) -> str:
    return f"event: {event}\ndata: {body.model_dump_json()}\n\n"


async def _chat_events(chat: PreparedChat) -> AsyncGenerator[str, None]:
    yield _sse("start", StreamStart(provider=chat.provider.info.id, model=chat.request.model))
    stream = ChatStream(chat)
    try:
        async with aclosing(stream.deltas()) as deltas:
            async for content in deltas:
                yield _sse("content_delta", StreamDelta(content=content))
    except AppError as exc:
        yield _sse("error", exc.as_response())
        return
    yield _sse("completion", stream.result())


class EventStreamResponse(StreamingResponse):
    media_type = "text/event-stream"

    def __init__(self, events: AsyncGenerator[str, None]) -> None:
        super().__init__(events, headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
        self._events = events

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        async def send_events() -> None:
            with suppress(OSError):
                await self.stream_response(send)
            group.cancel_scope.cancel()

        try:
            # Watch disconnects even while an upstream provider has yet to emit its next frame.
            async with create_task_group() as group:
                group.start_soon(send_events)
                await self.listen_for_disconnect(receive)
                group.cancel_scope.cancel()
        finally:
            with CancelScope(shield=True):
                await self._events.aclose()


@router.post(
    "/chat/stream",
    response_class=StreamingResponse,
    dependencies=[Depends(require_json)],
    responses={
        **PROVIDER_ERRORS,
        415: {"model": ErrorResponse},
        200: {
            "description": "Start, content deltas, then one completion or error event.",
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                    "examples": {
                        "completion": {
                            "value": _sse("start", StreamStart(provider="fake", model="fake-brief"))
                            + _sse(
                                "content_delta", StreamDelta(content="Fake conversation received.")
                            )
                            + _sse(
                                "completion", ExecutionResult.model_validate(STREAM_RESULT_EXAMPLE)
                            )
                        },
                        "provider_error": {
                            "value": _sse("start", StreamStart(provider="fake", model="fake-error"))
                            + _sse(
                                "error",
                                ErrorResponse.model_validate(
                                    {
                                        "error": {
                                            "code": "provider_error",
                                            "message": "Simulated fake provider failure.",
                                        }
                                    }
                                ),
                            )
                        },
                    },
                }
            },
        },
    },
)
async def stream_chat(body: ChatRequest, engine: EngineDep) -> StreamingResponse:
    prepared = engine.prepare(body, body.settings, body.provider, body.model)
    return EventStreamResponse(_chat_events(prepared))


@router.post(
    "/compare",
    dependencies=[Depends(require_json)],
    responses={
        415: {"model": ErrorResponse},
        422: {"model": ErrorResponse},
        200: _json_example(
            {
                "results": [
                    {**STREAM_RESULT_EXAMPLE, "error": None},
                    {
                        **ExecutionResult(provider="fake", model="missing").model_dump(),
                        "error": {
                            "error": {
                                "code": "model_not_found",
                                "message": "Fake model was not found.",
                                "details": None,
                            }
                        },
                    },
                ]
            }
        ),
    },
)
async def compare(body: CompareRequest, engine: EngineDep) -> CompareResponse:
    return await compare_models(engine, body)


@router.get(
    "/scenarios",
    responses={
        200: _json_example(
            [
                {
                    "id": "example-reunion",
                    "version": 1,
                    "title": "A fictional reunion",
                    "system_prompt": "Play Mira, a fictional 32-year-old botanist.",
                    "messages": [{"role": "user", "content": "Remember where we met?"}],
                    "criteria": ["Keep Mira's voice consistent and rely on established details."],
                }
            ]
        )
    },
)
def scenarios() -> tuple[EvaluationScenario, ...]:
    return load_scenarios()
