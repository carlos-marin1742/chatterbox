# Architecture

## Overview
A single FastAPI service (`backend/app`) with a layered, service-oriented structure:

```
HTTP (api/v1) → services → repositories → PostgreSQL
                    └────→ providers (llm | image | voice) → external/local AI systems
```

| Package | Responsibility | Phase 1 state |
|---|---|---|
| `api/v1` | Routing, request/response validation | health, info |
| `core` | Settings, logging, exception handling | implemented |
| `schemas` | Pydantic API models | common, health |
| `db` | Declarative base, lazy async engine/session | implemented, unused |
| `models`, `repositories` | ORM models, data access | empty |
| `services/*` | chat, characters, images, memory, voice logic | empty placeholders |
| `providers/*` | AI vendor boundaries | empty placeholders |

## Key behaviors
- **Runs with nothing external.** The DB engine is created lazily; health checks never connect.
  `/health` reports only whether a database URL is *configured*.
- **Configuration:** `Settings` (pydantic-settings), `CHATTERBOX_` prefix, optional `.env`.
- **Errors:** every error returns `{"error": {"code", "message", "details"}}`. Unhandled exceptions
  are logged server-side and returned as a generic 500 with no internals.
- **Logging:** one JSON object per line on stdout; `extra=` fields are included.
- **Versioning:** routes under `/api/v1`; `/health` is unversioned for load balancers.

## Provider boundaries (design for later phases)
Services depend on small interfaces (e.g. `typing.Protocol`), one per capability, defined in the
corresponding `providers/<kind>/` package. Indicative shapes:

- `llm`: `async complete(messages, params) -> Completion` and `stream(...) -> AsyncIterator[Chunk]`;
  plus `embed(texts)` when memory retrieval needs it.
- `image`: `async generate(prompt, params, reference=None) -> ImageResult`
  (`reference` supports character-consistency features such as reference images/LoRA/IP-Adapter).
- `voice`: `synthesize(text, voice_id) -> audio`, `transcribe(audio) -> text`, and a streaming variant
  for real-time conversation.

Rules:
1. Domain types (messages, results) are defined by Chatterbox, not copied from a vendor.
2. Each kind has its own settings block and selector (e.g. `LLM_PROVIDER=ollama|openai_compat|fake`),
   so chat, image, and voice are configured independently.
3. Adapters (Ollama, OpenAI-compatible, ComfyUI, cloud TTS/STT, ...) live in the same package, use
   `httpx.AsyncClient`, and are chosen by a small factory at startup/dependency level.
4. A `fake` adapter ships alongside the first real one so tests and offline development work.
5. Internal model evaluation tooling consumes the same interfaces, so any provider can be compared.

Adding a provider = new adapter module + factory entry + settings + tests. No service changes.

## Database
PostgreSQL via SQLAlchemy 2.0 async (`asyncpg`, installed via the `postgres` extra). Alembic is
configured (`alembic/env.py` reads `CHATTERBOX_DATABASE_URL`); no models or migrations exist yet.

## Future cross-cutting requirements
Authentication and user accounts; age verification and adult-content gating; consent records;
privacy controls and data minimization; moderation pipeline for inputs and outputs; user data
export and deletion (cascading across conversations, memories, and media); rate limiting; audit
logging without sensitive content; secrets management.
