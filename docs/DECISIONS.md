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
