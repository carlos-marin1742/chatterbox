# Architectural Decisions

## ADR-001: Repo layout
`backend/` and `docs/` at repo root, as proposed. The Python package is `app` inside `backend/`
(run uvicorn from `backend/`). Placeholder packages contain only a docstring.

## ADR-002: Stdlib JSON logging
Structured logging via a ~25-line `logging.Formatter` rather than structlog, to avoid a dependency.
Revisit if request-scoped context (request IDs) is needed.

## ADR-003: `CHATTERBOX_` env prefix; comma-separated CORS origins
Avoids collisions with other tools' env vars. CORS origins are comma-separated for easy `.env`
editing; a wildcard is rejected so the setting is safe by default. CORS is disabled when empty.

## ADR-004: Database is optional and lazy
`database_url` is optional; the engine is created on first use. Health checks only report
"configured"/"not_configured" and never connect, so the app runs with no PostgreSQL.
`asyncpg` is an optional extra (`postgres`) to keep the base install small.

## ADR-005: Uniform error envelope
All errors (app, HTTP, validation, unhandled) return `{"error": {code, message, details}}`.
Unhandled errors never leak exception text.

## ADR-006: No provider code yet
Provider boundaries are documented in `ARCHITECTURE.md` but not coded, to avoid guessing interfaces
before the first real adapter (Phase 2) informs them.

## ADR-007: Unversioned `/health` plus `/api/v1/health`
Infrastructure probes get a stable path; the versioned one is part of the public API contract.

## ADR-008: Python pinned to 3.12
`requires-python = ">=3.12,<3.13"` matches the project requirement and the tested interpreter.

## ADR-009: Product and UI specifications

[DESIGN.md](../DESIGN.md) governs product requirements and [UI_DESIGN.md](../UI_DESIGN.md) governs
visual design and interaction. The owner approved the following baseline for the future consumer UI.

- Balanced Hybrid design direction with the Midnight Violet palette, Geist Sans typography, and a
  dark-first interface.
- A 4px spacing system, 8px, 12px, 16px, and 24px corner radii, and 150–250ms animation durations.
- A persistent desktop sidebar, a central workspace, an optional companion information panel, and
  mobile bottom navigation.
- Home/Companion, Chats, Experiences, Memories, and Settings as the primary navigation areas.

At adoption, this approval replaced the proposed four-destination navigation and settled the
visual direction. Discovery placement, mobile Settings and responsive breakpoints remained open.
[ADR-010](#adr-010-roadmap-and-ui-refinements) records the subsequent decisions.

## ADR-010: Roadmap and UI refinements

**Status:** Accepted.

### Context

The product specification and engineering roadmap assigned different phases to persistence,
image generation and the consumer frontend. ADR-009 approved the visual and shell baseline
and left discovery placement, mobile Settings and breakpoint values open.

### Decision

- Adopt the nine-phase order in the [official roadmap](ROADMAP.md). Keep LLM evaluation in
  Phase 2, evaluate character image generation in Phase 3, and schedule the consumer frontend
  and design system in Phase 6. Relationship Experiences, Voice Integration and Production
  Readiness follow in Phases 7, 8 and 9.
- Introduce database models, migrations and repositories with the features that need them,
  especially the Character Engine in Phase 4 and the Conversation and Memory Engine in Phase 5.
- Address security, privacy and safety throughout development. Phase 9 covers final production
  hardening and launch preparation.
- Keep the ADR-009 visual baseline and approved tokens. Desktop primary navigation is Home,
  Chats, Experiences, Memories and Settings. Home links to existing companions and a dedicated
  character discovery subpage. Mobile bottom navigation includes Home, Chats, Experiences and
  Memories. Mobile Settings is accessible from the profile/avatar menu.
- Adopt initial breakpoint guidelines. Below 768px use the mobile layout. At 768–1023px use a
  collapsible tablet sidebar. At 1024–1279px use a persistent desktop sidebar. At 1280px and
  above allow the optional contextual companion panel, and at 1536px and above expand the
  workspace. [UI_DESIGN.md](../UI_DESIGN.md#initial-responsive-breakpoints) specifies the shell.

### Rationale and consequences

The previous engineering sequence scheduled a separate database phase before image evaluation
and the consumer frontend after voice.
Evaluating model quality first lets the character, conversation and frontend phases build on
what the playgrounds establish. Adding persistence alongside features lets actual data needs
drive schemas and repositories. The navigation gives returning users direct access to companions
and makes character discovery available from Home.

Phase status is tracked in the official roadmap and requires verified implementation and
testing. Phase 6 may refine the initial breakpoint values. Detailed semantic UI tokens and
reusable component specifications will be finalized before or during Phase 6.

## ADR-011: Development image engine and playground

**Status:** Implemented for Phase 3A.

Chatterbox needs to test image contracts, scheduling, provenance and evaluation before the
owner's hardware is verified or a model is chosen. The image provider contract and discovery
registry are independent of chat. Adapters advertise model-level support and receive normalized
requests and reference bytes. Chatterbox validates requests, owns job and asset IDs, persists
media and normalizes errors. The bundled adapter generates labeled synthetic patterns.

Use a single-process FIFO with conservative concurrency and bounded job history, plus a
bounded private filesystem media store. Job metadata is retained in memory and exportable over
the development API. Media manifests persist independently under their own retention policy.
Pillow decodes and re-encodes bounded PNG, JPEG and WebP raster data. The CLI operates through
the same opted-in loopback API so its jobs and assets remain in the server's namespace.

A distributed queue, database-backed jobs and cloud storage would add operational dependencies
before an inference workload exists. An in-process CLI engine would create a separate job
namespace on each invocation. The selected design supports offline reproducible workflow tests
and requires a single worker. Durable jobs, production access controls, reference safeguards
and actual inference remain future work. Provider, model and hardware decisions require
separate evaluation. [Image engine design](IMAGE_ENGINE.md)

## ADR-012: Hybrid image providers

**Status:** Accepted. Phase 3B engineering implementation is tracked in the roadmap.

### Context

The owner approved starting cloud image experiments independently of the Lenovo Legion 7A
hardware check. The existing image engine already owns jobs, asset validation, and evaluation
records. Final production models depend on measured character consistency, quality, latency,
cost and operating requirements.

### Decision

Use OpenAI as the first cloud image provider. Integrate the direct Image API with HTTPX and map
generation and reference edits in one image adapter. Retain the synthetic provider for offline
tests. Keep chat provider configuration independent. Integrate ComfyUI later, after verifying
local hardware. Select production models after evaluating both approaches with the same
fictional adult scenarios and manual rubric.

### Rationale and consequences

The HTTPX adapter uses the existing dependency and gives Chatterbox direct control over
request deadlines, response bounds and single-attempt semantics. The existing queue and
storage preserve one job and asset lifecycle across providers. Discovery reports configured
capabilities and observed access separately. Prompts and selected references cross a provider
boundary on submission. Live use requires an explicit opt-in and real-photo transfers require
explicit developer authorization. Cloud job cancellation is local and does not confirm remote
cancellation or avoid charges. The developer playground stays disabled in production.
[OpenAI provider contract and operating instructions](OPENAI_IMAGE_PROVIDER.md)
