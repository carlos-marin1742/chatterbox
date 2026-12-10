# Architecture

## Overview
A single FastAPI service (`backend/app`) with a layered, service-oriented structure:

```
HTTP (api/v1) → services → repositories → PostgreSQL
                    └────→ providers (llm | image | voice) → external/local AI systems
```

| Package | Responsibility | Current implementation |
|---|---|---|
| `api/v1` | Routing, request/response validation | health, info, opt-in chat and image playgrounds |
| `core` | Settings, logging, exception handling | implemented |
| `schemas` | Pydantic API models | common, health, LLM and image |
| `db` | Declarative base, lazy async engine/session | implemented, unused |
| `models`, `repositories` | ORM models, data access | empty |
| `services/*` | chat, characters, images, memory, voice logic | chat engine and image playground foundation |
| `providers/*` | AI vendor boundaries | LLM fake and Ollama adapters, synthetic and OpenAI image adapters |

## Product and UI scope

[DESIGN.md](../DESIGN.md) defines the product. [UI_DESIGN.md](../UI_DESIGN.md) defines the future
consumer interface. [ADR-009](DECISIONS.md#adr-009-product-and-ui-specifications) records the
approved UI baseline, and [ADR-010](DECISIONS.md#adr-010-roadmap-and-ui-refinements) records its
navigation and responsive refinements. The [roadmap](ROADMAP.md) sets phase order and
implementation scope. Internal model playgrounds are developer tools and require separate approval
to appear in consumer navigation.

## Key behaviors
- **Runs with nothing external.** The DB engine is created lazily; health checks never connect.
  `/health` reports only whether a database URL is *configured*.
- **Configuration:** `Settings` (pydantic-settings), `CHATTERBOX_` prefix, optional `.env`.
- **Errors:** every error returns `{"error": {"code", "message", "details"}}`. Unhandled exceptions
  are logged server-side and returned as a generic 500 with no internals.
- **Logging:** one JSON object per line on stdout; `extra=` fields are included.
- **Versioning:** routes under `/api/v1`; `/health` is unversioned for load balancers.

## Provider boundaries
Services depend on small interfaces (e.g. `typing.Protocol`), one per capability, defined in the
corresponding `providers/<kind>/` package. Indicative shapes:

- `llm`: `async complete(messages, params) -> Completion` and `stream(...) -> AsyncIterator[Chunk]`;
  plus `embed(texts)` when memory retrieval needs it.
- `image`: `async generate(request, report_progress) -> ImageProviderResult` plus provider and
  model discovery for implemented capabilities.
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

Phase 2 implements the text provider contract in `app/providers/llm/`. The registry exposes
capabilities and installed-model discovery. The chat engine validates conversation limits and
prepares a provider-independent request. Streaming and benchmarking reuse the same provider stream
for content, completion metrics and cancellation. The API translates stream events to SSE, and the
developer CLI invokes the engine directly. Neither provider discovery nor process startup connects
to Ollama. The playground API is development-oriented, opt-in, and disabled in production.
Conversation input is request-scoped. The CLI can save explicitly requested local exports.
See the [playground usage and evaluation guide](../README.md#phase-2-model-playground).

Phase 3A implements the independent image boundary in `app/providers/image/`. A single-process
job manager executes validated requests and reports status. A local store validates and
re-encodes raster media and returns opaque asset IDs. The test adapter returns synthetic
patterns and normalized metadata. The image CLI works through the independently opted-in
development API. See [ADR-011](DECISIONS.md#adr-011-development-image-engine-and-playground),
the [image engine](IMAGE_ENGINE.md) and the [API and CLI contract](IMAGE_PLAYGROUND.md).

Phase 3B adds the OpenAI Image API through the same registry, engine, queue and media store.
The HTTPX adapter handles the provider protocol, its model capabilities, request identifiers,
error normalization and optional usage. Its pricing module estimates costs from reported usage.
Discovery is local. Paid calls require provider enablement, credentials and a separate live-test
opt-in. Reference edits require an explicit developer attestation for external transfer. The
developer service remains unavailable in production. ComfyUI is the approved future local
integration after hardware verification. [ADR-012](DECISIONS.md#adr-012-hybrid-image-providers)

## Database
PostgreSQL via SQLAlchemy 2.0 async (`asyncpg`, installed via the `postgres` extra). Alembic is
configured through `Settings` and `CHATTERBOX_DATABASE_URL`. The Phase 1 checkout has the
declarative base and lazy session setup. Database models, migrations and repositories will be
introduced incrementally as features need them, especially in Phase 4 (Character Engine) and
Phase 5 (Conversation and Memory Engine).

## Cross-cutting requirements

Consider security, privacy and safety in every phase. Design and implement applicable safeguards
as features introduce risk or store user data. Enforce the relevant safeguards before public access
and use Phase 9 for final production hardening and launch preparation.

Requirements include authentication and user accounts, age verification and adult-content gating,
consent records, privacy controls and data minimization, input and output moderation, user data
export and deletion across conversations, memories and media, rate limiting, audit logging without
sensitive content, and secrets management.
