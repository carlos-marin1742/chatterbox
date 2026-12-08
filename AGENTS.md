# AGENTS.md — instructions for coding agents

## Purpose
Chatterbox is an AI companionship / relationship / interactive-storytelling platform. The backend
is a modular FastAPI service. Read `docs/ARCHITECTURE.md` and `docs/DECISIONS.md` before changing
structure. Current phase and scope: `docs/ROADMAP.md`. Do not build features from a later phase.

## Architecture
Layering (dependencies point downward only):
`api` (HTTP) → `services` (business logic) → `repositories` (data) / `providers` (AI vendors).
- `app/core`: config, logging, exceptions. `app/schemas`: Pydantic API models.
- `app/models` + `app/db`: SQLAlchemy 2.0 async. `alembic/`: migrations.
- Endpoints stay thin; no business logic or vendor SDK calls in route handlers.

## Coding conventions
- Python 3.12, type hints everywhere, `async` for I/O. Pydantic v2 / SQLAlchemy 2.0 styles only.
- Ruff is the linter and formatter (config in `backend/pyproject.toml`). Line length 100.
- Configuration only via `app.core.config.Settings` (`CHATTERBOX_*` env vars). No `os.environ`
  reads elsewhere. Document every new setting in `backend/.env.example`.
- Errors: raise `AppError` subclasses; responses use the `{"error": {...}}` envelope.
- Logging via stdlib `logging`; never log secrets, tokens, or message content/PII.
- Keep it simple: no empty classes, speculative abstractions, or unused dependencies.

## Provider abstraction (mandatory)
- Services depend on provider **interfaces** (`providers/llm|image|voice`), never on a vendor
  SDK, URL, or model name. Vendor code lives only in adapters inside those packages.
- Chat, image, and voice providers are configured independently via settings.
- Adapters use `httpx.AsyncClient`; no heavy ML libraries in the backend, no model downloads.
- Every adapter needs a fake/in-memory counterpart so tests need no network.

## Testing
- Add or update tests with every behavior change. Run from `backend/`:
  `ruff check .`, `ruff format --check .`, `pytest`.
- Tests must not need network, external AI services, or a running database. Construct
  `Settings(_env_file=None, ...)` so a local `.env` cannot affect results.
- **Never claim tests or lint passed unless you actually ran them and saw the output.** Report
  the real result, including failures and skipped checks.

## Security and safety
- No secrets, credentials, media, model weights, virtual environments, or local DBs in git.
- Health/info endpoints must never expose secrets or connection strings.
- CORS origins are explicit (no wildcard). Keep `DEBUG` off in production.
- Future-required (see `docs/ARCHITECTURE.md`): age safeguards, consent, privacy, content
  moderation, user data deletion. Do not ship user-facing features that bypass them.

## Working rules
- Make only the changes the task requires; avoid unrelated refactors or reformatting.
- Do not commit or push without explicit user approval.
- Report blockers, assumptions, and incomplete work plainly instead of papering over them.
