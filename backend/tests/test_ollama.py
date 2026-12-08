import json
from collections.abc import AsyncIterator

import httpx
import pytest
from anyio import Event, fail_after, sleep_forever
from fastapi.testclient import TestClient
from starlette.types import Message

from app.api.v1.endpoints.playground import EventStreamResponse, _chat_events
from app.core.config import Settings
from app.main import create_app
from app.providers.llm.base import LLMRequest, ProviderFinished
from app.providers.llm.ollama import OllamaProvider
from app.providers.llm.registry import ProviderRegistry
from app.schemas.llm import ChatRequest, CompareRequest
from app.services.chat.benchmark import compare_models
from app.services.chat.engine import ChatEngine

CHAT = {
    "model": "local/model:tag",
    "system_prompt": "Stay in character.",
    "messages": [
        {"role": "user", "content": "Hello"},
        {"role": "assistant", "content": "Hello, traveler."},
        {"role": "user", "content": "Can you help?"},
    ],
}
END_FRAME = {
    "message": {"role": "assistant", "content": "Hello!"},
    "done": True,
    "done_reason": "stop",
    "prompt_eval_count": 10,
    "eval_count": 4,
    "total_duration": 3_000_000_000,
    "load_duration": 500_000_000,
    "prompt_eval_duration": 250_000_000,
    "eval_duration": 2_000_000_000,
}


def _settings() -> Settings:
    return Settings(
        _env_file=None, environment="test", playground_enabled=True, llm_provider="ollama"
    )


def _engine(mock: httpx.MockTransport) -> ChatEngine:
    adapter = OllamaProvider("http://ollama.test", 3, 20, transport=mock)
    return ChatEngine(_settings(), ProviderRegistry([adapter]))


def _client(mock: httpx.MockTransport) -> TestClient:
    app = create_app(_settings())
    app.state.llm_engine = _engine(mock)
    return TestClient(app)


def test_ollama_discovery_is_installed_models_only() -> None:
    def send(request: httpx.Request) -> httpx.Response:
        assert request.method == "GET"
        assert request.url.path == "/api/tags"
        return httpx.Response(200, json={"models": [{"model": "local:tag"}, {"name": "old:tag"}]})

    client = _client(httpx.MockTransport(send))
    assert client.get("/api/v1/playground/providers/ollama/models").json() == [
        {"id": "local:tag"},
        {"id": "old:tag"},
    ]


def test_ollama_nonstreaming_maps_history_settings_and_metrics() -> None:
    def send(request: httpx.Request) -> httpx.Response:
        assert request.method == "POST"
        assert request.url.path == "/api/chat"
        assert request.extensions["timeout"]["connect"] == 3
        assert request.extensions["timeout"]["read"] == 20
        assert json.loads(request.content) == {
            "model": CHAT["model"],
            "messages": [{"role": "system", "content": CHAT["system_prompt"]}, *CHAT["messages"]],
            "stream": False,
            "options": {
                "temperature": 0.7,
                "top_p": 0.9,
                "top_k": 30,
                "num_predict": 100,
                "num_ctx": 4096,
                "repeat_penalty": 1.1,
                "seed": 42,
            },
        }
        return httpx.Response(200, json=END_FRAME)

    client = _client(httpx.MockTransport(send))
    response = client.post(
        "/api/v1/playground/chat",
        json={
            **CHAT,
            "settings": {
                "temperature": 0.7,
                "top_p": 0.9,
                "top_k": 30,
                "max_output_tokens": 100,
                "context_window": 4096,
                "repeat_penalty": 1.1,
                "seed": 42,
            },
        },
    )
    assert response.status_code == 200
    result = response.json()
    assert result["model"] == CHAT["model"]
    assert result["content"] == "Hello!"
    assert result["finish_reason"] == "stop"
    assert result["reported"] == {
        "prompt_tokens": 10,
        "generated_tokens": 4,
        "total_duration_ms": 3000,
        "model_loading_ms": 500,
        "prompt_evaluation_ms": 250,
        "generation_ms": 2000,
        "tokens_per_second": 2,
    }
    assert result["measured"]["time_to_first_content_token_ms"] is None


@pytest.mark.parametrize(
    ("problem", "status", "code"),
    [
        (httpx.ConnectError("private upstream URL"), 503, "provider_unavailable"),
        (httpx.ReadTimeout("private upstream URL"), 504, "provider_timeout"),
        (404, 404, "model_not_found"),
        (500, 502, "provider_error"),
        (200, 502, "provider_error"),
    ],
)
def test_ollama_errors_are_normalized_without_fallback(
    problem: int | Exception, status: int, code: str
) -> None:
    def send(_: httpx.Request) -> httpx.Response:
        if isinstance(problem, Exception):
            raise problem
        return httpx.Response(problem, text="private upstream URL")

    client = _client(httpx.MockTransport(send))
    response = client.post("/api/v1/playground/chat", json=CHAT)
    assert response.status_code == status
    assert response.json()["error"]["code"] == code
    assert "private" not in response.text
    assert client.get("/health").status_code == 200


class _TrackedStream(httpx.AsyncByteStream):
    def __init__(self, data: list[bytes], *, block: bool = False) -> None:
        self.data = data
        self.block = block
        self.waiting = Event()
        self.closed = False

    async def __aiter__(self) -> AsyncIterator[bytes]:
        for chunk in self.data:
            yield chunk
        if self.block:
            self.waiting.set()
            await sleep_forever()

    async def aclose(self) -> None:
        self.closed = True


@pytest.mark.parametrize(
    ("terminal_frame", "event", "completion_detail"),
    [
        (
            {"done": True, "eval_count": 0, "eval_duration": 0},
            "completion",
            '"tokens_per_second":null',
        ),
        ({"error": "private prompt text"}, "error", "provider_error"),
        (None, "error", "provider_stream_interrupted"),
    ],
)
def test_ndjson_stream_outcomes(
    terminal_frame: dict | None, event: str, completion_detail: str
) -> None:
    def send(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        chunks = [b'{"message":{"content":"","thinking":"private"},', b'"done":false}\n\n']
        chunks.extend([b'{"message":{"cont', b'ent":"Hello"},"done":false}\r\n'])
        if terminal_frame is not None:
            chunks.append(json.dumps(terminal_frame).encode() + b"\n")
        return httpx.Response(200, stream=_TrackedStream(chunks))

    client = _client(httpx.MockTransport(send))
    response = client.post("/api/v1/playground/chat/stream", json=CHAT)
    assert response.status_code == 200
    assert [line for line in response.text.splitlines() if line.startswith("event: ")] == [
        "event: start",
        "event: content_delta",
        f"event: {event}",
    ]
    assert completion_detail in response.text
    assert "private" not in response.text


async def test_sse_disconnect_cancels_blocked_ollama_and_closes_stream() -> None:
    stream = _TrackedStream([], block=True)
    engine = _engine(httpx.MockTransport(lambda _: httpx.Response(200, stream=stream)))
    request = ChatRequest.model_validate(CHAT)
    prepared = engine.prepare(request, request.settings, request.provider, request.model)
    response = EventStreamResponse(_chat_events(prepared))
    sent: list[Message] = []

    async def receive() -> Message:
        await stream.waiting.wait()
        return {"type": "http.disconnect"}

    async def send(message: Message) -> None:
        sent.append(message)

    with fail_after(2):
        await response({"type": "http", "asgi": {"spec_version": "2.4"}}, receive, send)

    assert stream.closed
    assert b"event: start" in sent[1]["body"]
    assert len(sent) == 2


async def test_benchmarks_close_each_stream_before_starting_next_target() -> None:
    requests: list[dict] = []
    active: list[_TrackedStream] = []

    def send(request: httpx.Request) -> httpx.Response:
        assert all(stream.closed for stream in active)
        requests.append(json.loads(request.content))
        frame = {"error": "private"} if len(requests) == 1 else END_FRAME
        stream = _TrackedStream([json.dumps(frame).encode() + b"\n"], block=True)
        active.append(stream)
        return httpx.Response(200, stream=stream)

    engine = _engine(httpx.MockTransport(send))
    request = CompareRequest.model_validate(
        {
            "targets": [{"model": "broken"}, {"model": "working"}],
            "messages": CHAT["messages"],
            "system_prompt": CHAT["system_prompt"],
            "settings": {"seed": 42},
        }
    )
    with fail_after(2):
        response = await compare_models(engine, request)
    bad, good = response.results
    assert bad.error is not None and good.error is None
    assert good.content == "Hello!"
    assert all(stream.closed for stream in active)
    assert [request.pop("model") for request in requests] == ["broken", "working"]
    assert requests[0] == requests[1]


async def test_terminal_frame_without_content_preserves_unavailable_metrics() -> None:
    stream = _TrackedStream([b'{"done":true,"eval_count":0,"eval_duration":0}\n'])
    adapter = OllamaProvider(
        "http://ollama.test",
        3,
        20,
        transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=stream)),
    )
    chat = ChatRequest.model_validate(CHAT)
    assert chat.model is not None
    chunks = [chunk async for chunk in adapter.stream(LLMRequest(chat.model, chat, chat.settings))]
    assert len(chunks) == 1
    final = chunks[0]
    assert isinstance(final, ProviderFinished)
    assert final.metrics.generated_tokens == 0
    assert final.metrics.generation_ms == 0
    assert final.metrics.tokens_per_second is None
    assert final.metrics.prompt_tokens is None
