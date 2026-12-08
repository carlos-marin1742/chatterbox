"""Collect content and timings from a provider stream as it is consumed."""

from collections.abc import AsyncGenerator
from contextlib import aclosing
from time import perf_counter

from app.providers.llm.base import InterruptedStreamError, ProviderDelta, ProviderFinished
from app.schemas.llm import ExecutionResult, MeasuredMetrics, ProviderMetrics
from app.services.chat.engine import PreparedChat


class ChatStream:
    def __init__(self, chat: PreparedChat) -> None:
        self._chat = chat
        self._content: list[str] = []
        self._finished: ProviderFinished | None = None
        self._measured = MeasuredMetrics()

    async def deltas(self) -> AsyncGenerator[str, None]:
        start = perf_counter()
        first_content_ms = None
        try:
            async with aclosing(self._chat.provider.stream(self._chat.request)) as stream:
                async for event in stream:
                    if isinstance(event, ProviderDelta):
                        if event.content:
                            if first_content_ms is None:
                                first_content_ms = (perf_counter() - start) * 1_000
                            self._content.append(event.content)
                            yield event.content
                        continue
                    self._finished = event
                    return
                raise InterruptedStreamError("The provider stream ended before completion.")
        finally:
            self._measured = MeasuredMetrics(
                total_latency_ms=(perf_counter() - start) * 1_000,
                time_to_first_content_token_ms=first_content_ms,
            )

    def result(self) -> ExecutionResult:
        return ExecutionResult(
            provider=self._chat.provider.info.id,
            model=self._chat.request.model,
            content="".join(self._content) if self._content or self._finished else None,
            finish_reason=self._finished.finish_reason if self._finished else None,
            measured=self._measured,
            reported=self._finished.metrics if self._finished else ProviderMetrics(),
        )
