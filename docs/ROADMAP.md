# Roadmap

This is the official development order and verified implementation status. Mark a phase complete
only after verifying its implementation and tests and obtaining owner acceptance.
[ADR-010](DECISIONS.md#adr-010-roadmap-and-ui-refinements) records approval of this sequence.

| Phase | Name | Scope | Status |
|---|---|---|---|
| 1 | Backend Foundation | FastAPI skeleton, configuration, logging, errors, health/info, tests and documentation | **Implemented and verified** |
| 2 | LLM Engine and Model Testing Playground | Provider-independent LLM engine, deterministic fake provider, Ollama adapter and internal model-testing playground | **Implemented, owner acceptance pending** |
| 3 | Character Image Generation Playground | Internal image generation experiments and character identity consistency evaluation | Planned |
| 4 | Character Engine | Character definitions, personalities, appearance and customization | Planned |
| 5 | Conversation and Memory Engine | Conversation history, context and user-controlled durable memories | Planned |
| 6 | Frontend and Design System | Consumer application shell, responsive layouts and reusable design system | Planned |
| 7 | Relationship Experiences | Interactive stories, virtual dates, relationship progression and shared moments | Planned |
| 8 | Voice Integration | Voice messages and real-time voice conversation | Planned |
| 9 | Production Readiness | Final production hardening and launch preparation | Planned |

Introduce database models, migrations and repositories incrementally as features require them,
especially in Phases 4 and 5. Consider security, privacy and safety in every phase. Design
applicable safeguards as risks and data needs arise, and enforce them before public access.
See the [cross-cutting architecture requirements](ARCHITECTURE.md#cross-cutting-requirements).

## Verification in this checkout

- Phase 1 passed Ruff lint and format checks and all 16 backend tests, including HTTP health and
  info endpoint tests. Live PostgreSQL connectivity remains unverified.
- Phase 2 passed Ruff lint, Ruff format checks, and all 59 backend tests. Live Ollama verification
  covered installed model discovery, non-streaming chat, SSE, and a sequential comparison of
  `llama3.2:3b` and `phi3:mini`. Manual evaluation ratings remain open.

## Product and UI specifications

[DESIGN.md](../DESIGN.md) defines the product scope. [UI_DESIGN.md](../UI_DESIGN.md) defines the
consumer UI and initial responsive guidelines. Detailed semantic UI tokens and reusable
component specifications will be finalized before or during Phase 6.
