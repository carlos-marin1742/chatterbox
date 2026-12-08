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
