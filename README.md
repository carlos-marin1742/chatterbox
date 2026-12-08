# Chatterbox

An AI-powered relationship, companionship, and interactive-storytelling platform built around
persistent relationships, shared experiences, character consistency, and meaningful memories.

**Status: Phase 1 — backend foundation.** Only the FastAPI skeleton exists: configuration, logging,
error handling, health/info endpoints, and test/lint tooling. No AI providers, database tables,
authentication, or frontend yet.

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

### Optional: PostgreSQL

Not needed in Phase 1. When ready: `python -m pip install -e ".[postgres]"`, set
`CHATTERBOX_DATABASE_URL`, then `alembic upgrade head` (no migrations exist yet).

## Documentation

- [docs/PRODUCT_VISION.md](docs/PRODUCT_VISION.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/ROADMAP.md](docs/ROADMAP.md)
- [docs/DECISIONS.md](docs/DECISIONS.md)
- [AGENTS.md](AGENTS.md) — instructions for coding agents
