# Roadmap

| Phase | Scope | Status |
|---|---|---|
| 1 | Backend foundation: FastAPI skeleton, config, logging, errors, health/info, tests, docs | **Done** |
| 2 | Provider interfaces + fake adapters; first LLM adapter (Ollama / OpenAI-compatible); model test harness | Planned |
| 3 | Database models and migrations: characters, conversations, messages | Planned |
| 4 | Chat service, character personalities, short-term memory | Planned |
| 5 | Long-term memory, relationship progression | Planned |
| 6 | Image generation and consistent character appearance; albums | Planned |
| 7 | Voice messages, then real-time voice | Planned |
| 8 | Frontend, authentication, age/consent/moderation/deletion, payments | Planned |

Safety, consent, and privacy requirements (see `PRODUCT_VISION.md`) must be designed no later than
Phase 3 (the first phase that stores user data), and enforced before any public access.
