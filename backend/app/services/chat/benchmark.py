"""Run model comparisons one target at a time using the same conversation and options."""

from app.core.exceptions import AppError
from app.schemas.llm import BenchmarkResult, CompareRequest, CompareResponse, ModelTarget
from app.services.chat.engine import ChatEngine
from app.services.chat.streaming import ChatStream


async def compare_models(engine: ChatEngine, request: CompareRequest) -> CompareResponse:
    engine.validate_conversation(request)
    return CompareResponse(
        results=[await _benchmark_model(engine, request, target) for target in request.targets]
    )


async def _benchmark_model(
    engine: ChatEngine, request: CompareRequest, target: ModelTarget
) -> BenchmarkResult:
    provider = target.provider or engine.default_provider
    try:
        chat = engine.prepare(request, request.settings, provider, target.model)
    except AppError as exc:
        return BenchmarkResult(provider=provider, model=target.model, error=exc.as_response())

    stream = ChatStream(chat)
    error = None
    try:
        async for _ in stream.deltas():
            pass
    except AppError as exc:
        error = exc.as_response()
    return BenchmarkResult(**stream.result().model_dump(), error=error)
