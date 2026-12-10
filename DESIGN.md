# Chatterbox — Product & Design Specification

Status: living specification | Initial baseline: 2026-12-08

This document records product direction, design principles and cross-cutting constraints. It is not a claim that planned features are implemented. Decisions marked **Proposed** require owner approval before they become binding. See `docs/ARCHITECTURE.md` for technical details, `docs/DECISIONS.md` for architectural decision records (ADRs), and `docs/ROADMAP.md` for implementation status.

## 1. Product vision

Chatterbox is an AI relationship, companionship, dating simulation and interactive storytelling platform inspired by Flipped. Its differentiator is a continuing fictional relationship with shared experiences, recognizable characters and revisitable memories, rather than isolated chat sessions.

Core promise: create a character, get to know them, share experiences and build an album of memorable moments over time. Characters are clearly identified as AI-generated fictional personas, not real people.

## 2. Product principles

- **Character first:** coherent personality, backstory, voice and appearance across sessions.
- **Experience first:** conversation, virtual dates, stories and shared photographs form a connected experience.
- **User agency:** users control character customization, interaction pace, boundaries and stored memories.
- **AI quality before polish:** validate conversational and image quality before committing to a customer-facing interface.
- **Provider independence:** replace individual chat, image and voice providers without redesigning the product.
- **Trust by design:** transparent AI identity, privacy, consent, age safeguards and accessible controls. No manipulative retention mechanics or claims of genuine human feelings.

## 3. Planned product capabilities

| Capability | Intended experience | Status |
|---|---|---|
| Character discovery | Browse and select fictional adult characters | Planned |
| Character customization | Define appearance, personality, backstory and communication style | Planned |
| Conversation | Natural multi-turn chat, streaming and interactive storytelling | Planned |
| Relationship progression | User-controlled narrative milestones and evolving context | Planned |
| Virtual dates | Curated interactive experiences with choices and outcomes | Planned |
| Shared memories | Review, approve, edit or delete meaningful remembered moments | Planned |
| Character images | Generate recognizable fictional characters across settings and outfits | Planned |
| Photo album | Revisit generated images associated with experiences | Planned |
| Voice | Voice messages and eventually real-time calls | Planned |
| Internal model playgrounds | Compare chat and image providers independently | Planned |

Social features, public character sharing, monetization, and native mobile distribution are not committed MVP requirements. Evaluate them separately.

## 4. Experience and navigation

The approved desktop primary navigation is Home, Chats, Experiences, Memories and Settings.
Home provides access to existing companions and a dedicated character discovery subpage.
Mobile bottom navigation includes Home, Chats, Experiences and Memories. Mobile Settings is
available through the profile/avatar menu.

Planned screen content includes character cards, filters and previews in discovery, a conversation
list and focused chat with character context in Chats, curated virtual dates and interactive
stories in Experiences, and a timeline and photo album with memory controls in Memories. Make
character creation and privacy controls discoverable from relevant screens.

Example journey: discover or create a character → start a conversation → choose a virtual experience → generate an optional image of the moment → explicitly approve a meaningful memory → revisit it later. The user can decline, revise or delete saved content.

### Approved visual direction

The approved direction is Balanced Hybrid with the Midnight Violet palette, Geist Sans and a dark-first interface. Character photography is a focal point of the premium, intimate and cinematic experience. [UI_DESIGN.md](UI_DESIGN.md) specifies the approved tokens, responsive shell and initial breakpoint guidelines. Provide keyboard navigation, visible focus, accessible labels, sufficient contrast and reduced-motion support. Design loading, empty, error, offline and retry states alongside happy paths. Do not copy competitor branding or assets.

## 5. Character and relationship design

**Proposed conceptual model:** a character has a stable ID, fictional adult age, display name, appearance description, personality traits, backstory, communication style, boundaries and optional voice profile. Separate canonical character attributes from per-conversation context, user-specific relationship state and generated media. Version character definitions so evaluations are reproducible.

Relationship progression is a fictional narrative mechanism, not an assertion of real emotional attachment. Users can control pacing and reset or leave experiences without punishment. Avoid guilt, coercion, exclusivity pressure or discouragement of real-world relationships. Do not infer or persist sensitive personal traits without appropriate user choice.

## 6. AI chat and evaluation

The LLM service owns normalized requests, responses, streaming and provider selection. Provider adapters own vendor-specific transport and capabilities. Ollama is the first planned real provider; deterministic fake responses support tests and must never silently replace failed real inference. Cloud adapters are deferred.

Compare models on character adherence, natural conversation, context retention, emotional responsiveness, storytelling, instruction adherence, latency and resource usage. Use versioned scenarios, identical inputs where supported, and manual ratings distinct from objective performance metrics. Report unavailable metrics as null. Sequential comparisons are the default for local GPU testing. Do not claim model quality from mocked tests.

Proposed initial evaluation weights: character consistency 25%, natural conversation 20%, context retention 15%, emotional responsiveness 15%, storytelling 10%, instruction adherence 5%, speed 5%, resource efficiency 5%. These are adjustable hypotheses, not validated acceptance criteria.

## 7. Character image generation

The image engine is independent of the LLM engine. Prioritize identity consistency across scenes over one-off attractive outputs. Test text-to-image and reference-conditioned generation, with reproducible parameters and clear provenance. The approved hybrid strategy uses OpenAI as the first cloud image provider and schedules ComfyUI as a future local image provider after hardware verification. Compare both approaches before selecting production models. [ADR-012](docs/DECISIONS.md#adr-012-hybrid-image-providers)

**Proposed** experiment metadata: character ID/version, model/checkpoint version, provider, workflow version, prompt, seed where supported, reference asset IDs, resolution, generation settings, duration and result status. Record reference consent/provenance; avoid generating nonconsensual intimate likenesses or sexualized minors. Use fictional adult test characters and appropriate rights-cleared assets.

Evaluate identity, visual quality, prompt adherence, pose/outfit/environment variation, latency, resource requirements and cost. A fixed seed alone does not guarantee identity consistency. Store generated files outside Git; keep metadata and media references separate. Consider asynchronous job status, cancellation, retries and deletion when implementing actual generation. Do not install models or initiate paid generation without approval.

The December 10, 2026 financial planning snapshot records image cost estimates and provider cost scenarios. Its proposed subscription prices and image credit allocations require owner approval before adoption. [Image generation costs](docs/IMAGE_GENERATION_COSTS.md)

## 8. Memory and media

**Proposed:** distinguish request-scoped conversation history, persistent messages, character canon, relationship state and user-approved durable memories. Memory candidates may be suggested but must be reviewable, editable and deletable. Define retrieval, retention and deletion semantics before implementing persistent memory. Photo albums link generated media to experiences and memories. User data must be isolated across accounts; removal workflows must cover derived data and media as applicable.

## 9. Technical direction

- Backend: Python 3.12, FastAPI, Pydantic v2, HTTPX, SQLAlchemy async, Alembic; PostgreSQL intended for persistence. Health checks remain independent of optional services.
- React, TypeScript and Vite are proposed for the Phase 6 consumer frontend. Internal model experiments can run independently of the consumer frontend.
- Chat, images and voice use independent services and provider configuration. Do not introduce a second application backend solely for AI integration.
- Environment configuration, safe defaults, structured logs, normalized errors, versioned APIs and automated tests are existing foundation decisions.
- Internal playgrounds must be local/development-oriented and disabled by default in production. Do not expose unrestricted inference endpoints publicly.
- Introduce database models, migrations and repositories as features need them, especially for the Character Engine and Conversation and Memory Engine. Defer pgvector, object storage, job queues, deployment infrastructure and authentication details until needed.
- Avoid premature abstraction, large framework dependencies, speculative infrastructure and silent provider fallback.

## 10. Safety, privacy and distribution

Consider security, privacy and safety in every phase. The proposed product is adult-oriented. Age assurance, content policy, consent and moderation design must be settled before public release. Romantic content is in scope. Exact mature-content boundaries, model/provider terms, jurisdictional requirements, payment processor rules and distribution policies remain unresolved and require explicit review. These obligations apply to local inference. Prohibit sexual exploitation of minors, nonconsensual intimate imagery and abusive uses. Clearly label AI-generated interactions and media. Protect secrets, minimize sensitive logs, provide data deletion and design abuse controls before launch. A web-first release is proposed. Native distribution remains open.

## 11. Implementation roadmap

[docs/ROADMAP.md](docs/ROADMAP.md) is the official record of phase order, scope and verified implementation status. [ADR-010](docs/DECISIONS.md#adr-010-roadmap-and-ui-refinements) records the approved sequence and UI refinements.

## 12. Decision governance

Read this file and relevant architecture/ADR documentation before implementing a feature. Follow explicit owner instructions; surface conflicts rather than silently choosing between specifications. Record accepted changes to product direction here and technical decisions in ADRs, with rationale, alternatives and consequences. Keep implementation status in the roadmap. Update linked documents together when necessary. Never turn a proposed decision into an accepted one without owner approval. Do not claim tests, live integrations or deployments succeeded without evidence.

Open decisions include the final brand/name, remaining UI details tracked in [UI_DESIGN.md](UI_DESIGN.md#open-decisions), target MVP and audience validation, model selection, mature-content policy, image workflow and storage, memory architecture, authentication, pricing, deployment and distribution.
