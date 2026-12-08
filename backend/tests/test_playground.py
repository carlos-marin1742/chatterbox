import json

import pytest
from fastapi.testclient import TestClient

from app.core.config import Settings
from app.main import create_app
from app.schemas.llm import CHAT_REQUEST_EXAMPLE
from app.services.chat.evaluation import load_scenarios

PREFIX = "/api/v1/playground"


@pytest.fixture
def playground() -> TestClient:
    return TestClient(
        create_app(
            Settings(
                _env_file=None,
                environment="test",
                playground_enabled=True,
                llm_provider="fake",
                llm_model="fake-echo",
            )
        )
    )


def test_playground_is_opt_in_and_unavailable_in_production() -> None:
    for settings in (
        Settings(_env_file=None, environment="development", playground_enabled=False),
        Settings(_env_file=None, environment="production", playground_enabled=True),
    ):
        with TestClient(create_app(settings)) as client:
            assert client.get("/health").status_code == 200
            assert client.get(f"{PREFIX}/providers").status_code == 404
            assert f"{PREFIX}/chat" not in client.get("/openapi.json").json()["paths"]


def test_discovery_and_openapi_examples(playground: TestClient) -> None:
    providers = playground.get(f"{PREFIX}/providers").json()
    assert [provider["id"] for provider in providers] == ["fake", "ollama"]
    assert providers[0]["generation_options"] == ["max_output_tokens"]
    assert len(providers[1]["generation_options"]) == 7
    assert playground.get(f"{PREFIX}/providers/fake/models").json() == [
        {"id": "fake-echo"},
        {"id": "fake-brief"},
        {"id": "fake-error"},
    ]
    assert playground.get(f"{PREFIX}/providers/missing/models").status_code == 404
    spec = playground.get("/openapi.json").json()
    paths = spec["paths"]
    for path in paths:
        if path.startswith(PREFIX):
            for operation in paths[path].values():
                assert operation["responses"]["200"]["content"]
    for path in ("chat", "chat/stream", "compare"):
        reference = paths[f"{PREFIX}/{path}"]["post"]["requestBody"]["content"]["application/json"][
            "schema"
        ]["$ref"]
        assert spec["components"]["schemas"][reference.rsplit("/", 1)[-1]]["examples"]
    assert paths[f"{PREFIX}/chat/stream"]["post"]["responses"]["200"]["content"][
        "text/event-stream"
    ]["examples"]


def test_chat_defaults_and_token_metrics(playground: TestClient) -> None:
    prompt = {
        "system_prompt": "You are Mira.",
        "messages": [
            {"role": "user", "content": "Good morning"},
            {"role": "assistant", "content": "Hello"},
            {"role": "user", "content": "Tell me something"},
        ],
        "settings": {"max_output_tokens": 3},
    }
    response = playground.post(f"{PREFIX}/chat", json=prompt)
    assert response.status_code == 200
    result = response.json()
    assert (result["provider"], result["model"]) == ("fake", "fake-echo")
    assert result["content"] == "Fake reply: Tell"
    assert result["finish_reason"] == "length"
    assert result["measured"]["total_latency_ms"] >= 0
    assert result["measured"]["time_to_first_content_token_ms"] is None
    assert result["reported"]["prompt_tokens"] == 9
    assert result["reported"]["generated_tokens"] == 3
    assert result["reported"]["generation_ms"] is None


@pytest.mark.parametrize(
    "settings",
    [
        {"temperature": 3},
        {"top_p": 0},
        {"top_k": -1},
        {"max_output_tokens": 0},
        {"context_window": 0},
        {"repeat_penalty": -1},
        {"seed": 2_147_483_648},
        {"seed": True},
        {"max_output_tokens": "12"},
        {"unexpected": 5},
    ],
)
def test_invalid_generation_settings(playground: TestClient, settings: dict) -> None:
    response = playground.post(
        f"{PREFIX}/chat", json={**CHAT_REQUEST_EXAMPLE, "settings": settings}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_unsupported_options_fail_before_sse_headers(playground: TestClient) -> None:
    response = playground.post(
        f"{PREFIX}/chat/stream", json={**CHAT_REQUEST_EXAMPLE, "settings": {"seed": 3}}
    )
    assert response.status_code == 422
    assert response.json()["error"] == {
        "code": "unsupported_generation_settings",
        "message": "The selected provider does not support all requested settings.",
        "details": {"settings": ["seed"]},
    }


def test_default_model_does_not_cross_provider_boundaries(playground: TestClient) -> None:
    response = playground.post(
        f"{PREFIX}/chat", json={**CHAT_REQUEST_EXAMPLE, "provider": "ollama", "model": None}
    )
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_chat_input"


@pytest.mark.parametrize(
    ("settings", "body"),
    [
        ({"llm_max_messages": 1}, CHAT_REQUEST_EXAMPLE),
        ({"llm_max_message_chars": 19}, CHAT_REQUEST_EXAMPLE),
        ({"llm_max_conversation_chars": 72}, CHAT_REQUEST_EXAMPLE),
        (
            {"llm_max_message_chars": 10},
            {
                "model": "fake-echo",
                "system_prompt": "More than ten",
                "messages": [{"role": "user", "content": "Hi"}],
            },
        ),
    ],
)
def test_conversation_limits(settings: dict, body: dict) -> None:
    client = TestClient(
        create_app(
            Settings(
                _env_file=None,
                environment="test",
                playground_enabled=True,
                llm_provider="fake",
                **settings,
            )
        )
    )
    response = client.post(f"{PREFIX}/chat", json=body)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "invalid_chat_input"


def test_json_is_required(playground: TestClient) -> None:
    response = playground.post(
        f"{PREFIX}/chat",
        content=json.dumps(CHAT_REQUEST_EXAMPLE),
        headers={"Content-Type": "text/plain"},
    )
    assert response.status_code == 415
    assert response.json()["error"]["code"] == "json_required"


def _events(body: str) -> list[tuple[str, dict]]:
    return [
        (event[0].removeprefix("event: "), json.loads(event[1].removeprefix("data: ")))
        for frame in body.strip().split("\n\n")
        if (event := frame.splitlines())
    ]


def test_stream_emits_content_and_exactly_one_completion(playground: TestClient) -> None:
    response = playground.post(f"{PREFIX}/chat/stream", json=CHAT_REQUEST_EXAMPLE)
    assert response.headers["content-type"].startswith("text/event-stream")
    assert response.headers["cache-control"] == "no-store"
    events = _events(response.text)
    assert events[0] == ("start", {"provider": "fake", "model": "fake-echo"})
    assert all(event == "content_delta" for event, _ in events[1:-1])
    name, result = events[-1]
    assert name == "completion"
    assert result["content"] == "".join(delta["content"] for _, delta in events[1:-1])
    assert (
        0
        <= result["measured"]["time_to_first_content_token_ms"]
        <= (result["measured"]["total_latency_ms"])
    )


def test_stream_emits_error_after_delta_without_completion(playground: TestClient) -> None:
    response = playground.post(
        f"{PREFIX}/chat/stream", json={**CHAT_REQUEST_EXAMPLE, "model": "fake-error"}
    )
    assert response.status_code == 200
    events = _events(response.text)
    assert [event for event, _ in events] == ["start", "content_delta", "error"]
    assert events[-1][1]["error"]["code"] == "provider_error"


def test_compare_retains_partial_results_and_per_target_errors(playground: TestClient) -> None:
    body = {
        "messages": [{"role": "user", "content": "Hello!"}],
        "targets": [
            {"provider": "missing", "model": "unknown"},
            {"model": "fake-error"},
            {"model": "fake-brief"},
        ],
    }
    response = playground.post(f"{PREFIX}/compare", json=body)
    assert response.status_code == 200
    missing, failed, succeeded = response.json()["results"]
    assert missing["content"] is None
    assert missing["measured"]["total_latency_ms"] is None
    assert missing["error"]["error"]["code"] == "not_found"
    assert failed["content"] == "Fake"
    assert failed["finish_reason"] is None
    assert failed["measured"]["time_to_first_content_token_ms"] is not None
    assert failed["reported"]["generated_tokens"] is None
    assert failed["error"]["error"]["code"] == "provider_error"
    assert succeeded["error"] is None
    assert succeeded["reported"]["generated_tokens"] == 3


def test_scenarios_are_versioned_and_bundled(playground: TestClient) -> None:
    scenarios = load_scenarios()
    assert len(scenarios) == 3
    assert all(scenario.version >= 1 and scenario.criteria for scenario in scenarios)
    assert playground.get(f"{PREFIX}/scenarios").json() == [
        scenario.model_dump() for scenario in scenarios
    ]
