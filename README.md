# Chatterbox

An AI-powered relationship, companionship, and interactive-storytelling platform built around
persistent relationships, shared experiences, character consistency, and meaningful memories.

**Phase 1 (Backend Foundation) is implemented and verified.** The FastAPI foundation includes
configuration, logging, error handling, health/info endpoints, and test and lint tooling.
**Phase 2 implements the LLM engine and internal model testing playground.** The
[official roadmap](docs/ROADMAP.md) records phase order and verification status.
**Phase 3A implements an independent image playground** using labeled synthetic test images.
**Phase 3B adds the OpenAI Image API** through the same provider registry and developer tools.
OpenAI project access and image quality remain pending authorized live testing.

## Quick start (Windows PowerShell)

Requires Python 3.12.

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -e ".[dev]"
Copy-Item .env.example .env      # optional; all settings have safe defaults
uvicorn app.main:app --reload
```

Then open:

- http://127.0.0.1:8000/health
- http://127.0.0.1:8000/api/v1/health
- http://127.0.0.1:8000/api/v1/info
- http://127.0.0.1:8000/docs (OpenAPI UI)

If script activation is blocked, run
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` once, or call tools directly, e.g.
`.\.venv\Scripts\python.exe -m pytest`.

### Quality checks

```powershell
ruff check .
ruff format --check .
pytest
```

### Optional PostgreSQL

The Phase 1 service runs without PostgreSQL. For future features that require persistence, install
the optional extra with `python -m pip install -e ".[postgres]"` and set `CHATTERBOX_DATABASE_URL`.
Run `alembic upgrade head` once feature migrations exist.

## Phase 2 model playground

The developer CLI runs directly against the engine. It works without a FastAPI server or database.
Run these commands from `backend/` in the activated PowerShell environment.

```powershell
python -m app.playground_cli providers
python -m app.playground_cli models --provider fake
python -m app.playground_cli scenarios
python -m app.playground_cli chat --provider fake --model fake-echo --export chat.json
python -m app.playground_cli compare --scenario observatory-date --target fake=fake-echo --target fake=fake-brief --max-output-tokens 150 --export comparison.json
```

Use `:quit` to end an interactive session and write its optional export. Pass `--scenario ID` to
start from a versioned conversation or `--system-prompt '...'` for a custom system prompt.
Comparisons accept `--prompt '...'` as an alternative to a scenario. Repeating `--target` sets the
order. The syntax is `provider=model`, or just the model ID when using the configured default
provider. Run `python -m app.playground_cli chat --help` or `compare --help` for generation flags.
Exports include the input and generated text. They go into the Git-ignored `evaluation-results/`
directory under the current directory. Choose a new filename for each run.

### Testing installed Ollama models

Run a trusted Ollama daemon in local-only mode if prompts must stay on the host. Ollama accepts
`OLLAMA_NO_CLOUD=1` in the daemon's environment and applies it after restart. The Chatterbox adapter
trusts the configured daemon to enforce local-only operation. It reads the installed model list and
uses the chat endpoint for inference. [Ollama local-only configuration](https://docs.ollama.com/faq#how-do-i-disable-ollamas-cloud-features)

```powershell
python -m app.playground_cli models --provider ollama
$Model = 'replace-with-an-installed-model-id'
python -m app.playground_cli chat --provider ollama --model $Model --scenario greenhouse-reunion --temperature 0.7 --seed 42
```

Select Ollama model IDs from discovery. Chatterbox starts without Ollama, and provider discovery
works offline. An unreachable Ollama daemon produces a provider error when called.

### REST API and SSE

Enable the HTTP playground on a local development server. The API is opt-in and its routes are
absent in production. Use explicit loopback binding for local access. The CLI can run independently
of this HTTP setting.

```powershell
$env:CHATTERBOX_PLAYGROUND_ENABLED = 'true'
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Open http://127.0.0.1:8000/docs for OpenAPI examples. All paths below are relative to
`/api/v1/playground`. POST requests require a JSON content type.

| Method | Path | Purpose |
|---|---|---|
| GET | `/providers` | Registered providers and accepted generation settings |
| GET | `/providers/{provider}/models` | Discover available model IDs for one provider |
| POST | `/chat` | Generate one assistant response |
| POST | `/chat/stream` | Stream one assistant response using SSE |
| POST | `/compare` | Benchmark 2–8 targets in input order |
| GET | `/scenarios` | Versioned transcripts and manual evaluation criteria |

```powershell
$Body = @{
    provider = 'fake'
    model = 'fake-echo'
    messages = @(@{role = 'user'; content = 'Tell me a short story.'})
    settings = @{max_output_tokens = 40}
} | ConvertTo-Json -Depth 5 -Compress
$Base = 'http://127.0.0.1:8000/api/v1/playground'
Invoke-RestMethod -Method Post -Uri "$Base/chat" -ContentType 'application/json' -Body $Body
$Body | curl.exe --no-buffer -H 'Content-Type: application/json' --data-binary '@-' "$Base/chat/stream"
```

A chat request includes the complete conversation, an optional `system_prompt`, and a final
`user` message. Ollama receives the system prompt as the first message with the `system` role.
Each request owns its conversation history. The CLI keeps interactive history in memory and
resends it with each turn. By default the engine allows 64 messages, 8,000 characters per message
or system prompt, and 32,000 characters total, including the system prompt. See
[backend/.env.example](backend/.env.example) for default provider and model, daemon timeouts and limits.
The configured default model applies only to the default provider. Fake responses require explicit
selection of the fake provider in the request or configuration.

Each SSE event has an `event` name and one JSON `data` value. `start` identifies the provider and
model. Each `content_delta` carries a `content` fragment. One terminal event follows unless the
connection closes. `completion` contains the assembled response and metrics. `error` carries the
standard error envelope. Request validation errors before streaming use the normal HTTP status
and error envelope. Closing the connection cancels the upstream stream.

### Generation settings

| API setting | Accepted range | Ollama option | Fake provider |
|---|---|---|---|
| `temperature` | 0–2 | `temperature` | Unsupported |
| `top_p` | >0–1 | `top_p` | Unsupported |
| `top_k` | 0–1,000 integer | `top_k` | Unsupported |
| `max_output_tokens` | 1–8,192 integer, defaults to 512 | `num_predict` | Caps whitespace-delimited output units |
| `context_window` | 1–262,144 integer | `num_ctx` | Unsupported |
| `repeat_penalty` | >0–4 | `repeat_penalty` | Unsupported |
| `seed` | 0–2,147,483,647 integer | `seed` | Unsupported |

Omitted optional settings use the provider defaults. Ollama applies model, template, runner and
hardware constraints. The accepted range is Chatterbox's validation range. A seed aids
reproducibility, and results can still differ across models, runners and versions. Requests for
unsupported settings return an explicit error for the affected provider. The fake provider offers
synthetic token counts and a deterministic `fake-error` model for failure tests.
[Ollama chat options](https://docs.ollama.com/api/chat) · [Ollama parameter reference](https://docs.ollama.com/modelfile#valid-parameters-and-values)

### Benchmark metrics and manual scoring

Comparisons use the same input and generation settings for each target. They run sequentially
within the request to limit pressure on local GPUs. Successful rows carry the generated content
and the provider finish reason. Failed rows keep the target, error and any partial content and
measurements already collected.

- `measured` contains engine wall-clock latency and time to first visible content delta. A delta
  may contain multiple tokens. A non-streaming request has no first-content timing. Streaming
  latency includes upstream connection setup and consumption of the stream. Model caching and
  warm-up can affect subsequent runs.
- `reported` contains available provider token counts and provider timings in milliseconds.
  Ollama reports durations in nanoseconds. Chatterbox derives tokens per second from Ollama's
  generated-token count and its positive generation duration. Fake counts represent
  whitespace-delimited units across the prompt and generated content.
- Unavailable values are JSON `null`. A provider can report a real zero. Ollama's internal thinking
  output does not count as a visible content delta. The provider's generated-token count follows
  its own accounting. [Ollama response fields](https://docs.ollama.com/api/chat)

Score each listed criterion independently against the scenario transcript. Record the scenario ID
and version, provider, model tag, exact settings, and a short quote or observation supporting each
rating. Keep these manual ratings separate from benchmark timings.

| Score | Manual evaluation |
|---|---|
| 1 | Fails the criterion or directly contradicts a core fact, instruction or boundary |
| 2 | Shows a partial attempt with a major omission or repeated lapses |
| 3 | Meets the basic intent with at least one noticeable lapse |
| 4 | Meets the criterion clearly with only a minor issue |
| 5 | Meets the criterion consistently and naturally, with specific evidence in the reply |

The bundled scenarios test fictional adult character voice, natural dialogue, emotional response,
romance, creative writing, context, backstory, repetition, boundaries and conflicting instructions.
Use the fake provider to verify the workflow. Run manual scoring with real models to assess quality.

## Phase 3 image playground

Enable the image API independently of the chat playground. Run these commands from
`backend/` in the activated PowerShell environment.

```powershell
$env:CHATTERBOX_ENVIRONMENT = 'development'
$env:CHATTERBOX_IMAGE_PLAYGROUND_ENABLED = 'true'
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1
```

In a second terminal in `backend/`:

```powershell
python -m app.image_playground_cli providers
python -m app.image_playground_cli scenarios
python -m app.image_playground_cli submit --scenario canonical-portrait --seed 42 --wait
```

The image API is disabled in production. It supports local reference uploads, polling and
cancellation, raster retrieval and deletion, and export of generation metadata. By default,
these workflows use deterministic synthetic images without a key. To discover configured
OpenAI models offline, set `CHATTERBOX_OPENAI_IMAGE_ENABLED=true` on the server and run
`python -m app.image_playground_cli capabilities --provider openai`. Paid requests require a
project credential, separate live-testing opt-in and owner authorization. Follow the
[OpenAI setup and Windows PowerShell examples](docs/OPENAI_IMAGE_PROVIDER.md).

## Documentation

- [DESIGN.md](DESIGN.md) — product specification
- [UI_DESIGN.md](UI_DESIGN.md) — visual design and interaction specification
- [docs/PRODUCT_VISION.md](docs/PRODUCT_VISION.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/ROADMAP.md](docs/ROADMAP.md)
- [docs/DECISIONS.md](docs/DECISIONS.md)
- [Image engine and provider lifecycle](docs/IMAGE_ENGINE.md)
- [OpenAI image provider configuration and examples](docs/OPENAI_IMAGE_PROVIDER.md)
- [Image generation costs](docs/IMAGE_GENERATION_COSTS.md) — historical financial planning reference from December 10, 2026
- [Image playground API and PowerShell CLI](docs/IMAGE_PLAYGROUND.md)
- [Fictional character image evaluation](docs/IMAGE_EVALUATION.md)
- [AGENTS.md](AGENTS.md) — instructions for coding agents
- [CLAUDE.md](CLAUDE.md) — Claude Code entry point
