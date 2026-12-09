# Roadmap

This is the official development order and verified implementation status. Mark a phase complete
only after verifying its implementation and tests and obtaining owner acceptance.
[ADR-010](DECISIONS.md#adr-010-roadmap-and-ui-refinements) records approval of this sequence.

| Phase | Name | Scope | Status |
|---|---|---|---|
| 1 | Backend Foundation | FastAPI skeleton, configuration, logging, errors, health/info, tests and documentation | **Implemented and verified** |
| 2 | LLM Engine and Model Testing Playground | Provider-independent LLM engine, deterministic fake provider, Ollama adapter and internal model-testing playground | **Implemented, verified, and accepted (engineering)** |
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

## Phase 2 engineering acceptance

The owner accepted the Phase 2 engineering implementation on 2026-12-09 after reviewing the
verification results. Ruff lint and format checks passed, and all 59 backend tests passed.
Live Ollama verification covered installed model discovery, non-streaming chat, server-sent events
(SSE), and a sequential comparison of `llama3.2:3b` and `phi3:mini`. Model quality acceptance
remains open.

### Local benchmark scope

The benchmark ran on an Intel Core i7-8665U, AMD Radeon 550X with 2 GB VRAM, and 32 GB system RAM.
Benchmarking on the owner's Lenovo Legion 7A is pending, and its hardware configuration remains
to be verified for that run.

The comparison used one scenario (`greenhouse-reunion` v1) with identical inputs and generation
settings for both models. Each model ran once cold and once warm, for four measurements total
with one generated reply per run. This is a timing snapshot for that configuration. More trials
are needed to assess run-to-run variability. The original results remain in the local, Git-ignored
JSON export at `backend/evaluation-results/phase2-acceptance-20261209-093943.json`.

### Ongoing AI evaluation

- [ ] Select the final language model.
- [ ] Expand multi-turn character evaluations with consecutive generated replies.
- [ ] Evaluate long-term character personality consistency.
- [ ] Evaluate backstory adherence and context retention over longer conversations.
- [ ] Detect repetitive or generic responses across extended conversations.
- [ ] Score conversational quality manually using the scenario criteria.
- [ ] Measure CPU, GPU, RAM, and VRAM usage for each inference run.
- [ ] Benchmark on the owner's personal development machine, the Lenovo Legion 7A.

### Open testing maintenance

- [ ] Investigate Windows temporary-directory permissions. The default pytest run passed 57 tests
  and encountered two `tmp_path` setup errors. A rerun with `--basetemp` set to a writable
  workspace directory passed all 59 tests.
- [ ] Address the Starlette `TestClient` deprecation warning observed during the passing test run.

## Product and UI specifications

[DESIGN.md](../DESIGN.md) defines the product scope. [UI_DESIGN.md](../UI_DESIGN.md) defines the
consumer UI and initial responsive guidelines. Detailed semantic UI tokens and reusable
component specifications will be finalized before or during Phase 6.
