# TODO.md — Prioritized Backlog & Open Issues

> **Last updated:** 2026-12-26 (Session 1)
> **Rule:** Keep only verified completed items checked `[x]`. Add newly discovered bugs, warnings, and tech debt here immediately.

---

## P0 — Immediate / Before Next Coding Slice

- [ ] **Optional hygiene:** Create initial Git commit for Phase 1 foundation (`git add .` — verify no `.env`/secrets — then `git commit -m "chore: phase 1 foundation and permanent memory system"`).
- [ ] **P2.1:** Start Docker Desktop, boot `infra/docker-compose.yml` (`pgvector/pgvector:pg16`), and verify `docker compose` CLI + DB healthcheck.
- [ ] **P2.1:** Create SQLAlchemy 2.x DB session (`backend/app/db/`), ORM models (core + Multi-LLM config/trace/eval + `embedding_index_metadata`), and initial Alembic migration.

## P1 — Phase 2 (MVP Foundation) & Phase 3 (Multi-LLM Core)

- [ ] **P2.2:** Implement authentication (`register`, `login`, `/auth/me`, password hashing, JWT/session, clearly marked local-dev account mode).
- [ ] **P2.3:** Implement Project & Incident CRUD APIs with strict user/project scoping.
- [ ] **P2.4:** Implement safe log upload validation (`.log`, `.txt`, MIME/size/content checks, `redact_secrets` on ingest).
- [ ] **P2.5:** Implement deterministic Python log parser (timestamps, severity, error signatures, stack traces, counts) + unit tests against `sample_data/logs/`.
- [ ] **P2.6:** Create seed script loading sample project, MongoDB/Postgres timeout incidents, logs, runbook, diff, and INC-2026-014.
- [ ] **P2.7:** Build core frontend pages (`/login`, `/register`, `/dashboard`, `/incidents`, `/incidents/new`, `/incidents/[id]`).
- [ ] **P3.1:** Install LangChain v1-compatible packages (`langchain-core`, `langchain-google-genai>=4.0.0`, `langchain-groq>=1.2.0`, `langchain-nvidia-ai-endpoints>=1.0.0`) via `uv`.
- [ ] **P3.2:** Implement `backend/app/llm/` (`exceptions.py`, `model_registry.py`, `model_config.py`, `llm_factory.py` with `max_retries=0`, `fallback_handler.py`, `provider_health.py`, `provider_manager.py`).
- [ ] **P3.3:** Implement `/api/v1/llm/*` endpoints (list providers/models, live connectivity probe, per-agent model assignments, fallback preferences) — masked keys only.
- [ ] **P3.4:** Write mocked pytest suite for provider init, bad API keys, model selection, rate limits, fallback, capability gating, tool calling, structured outputs.

## P2 — Phase 4 (Embeddings + RAG), Phase 5 (Tools), Phase 6 (LangGraph)

- [ ] **P4.1:** Implement `backend/app/embeddings/` (`GoogleGenerativeAIEmbeddings` with `output_dimensionality=768`, `NVIDIAEmbeddings`, optional local extra) + dimension guard + controlled re-indexing workflow.
- [ ] **P4.2:** RAG ingestion pipeline (`.md`, `.txt`, `.log`, `.pdf`), doc-aware chunking preserving stack traces, metadata scoping, delete/re-index.
- [ ] **P4.3:** Hybrid retrieval (pgvector cosine + Postgres FTS + RRF/weighted fusion), citations, prompt-injection boundaries, `/knowledge-base` UI, `Recall@k` eval dataset.
- [ ] **P5.1:** Read-only LangChain tools (log parsing/search, knowledge search, labeled demo metrics, SSRF-safe allowlisted `check_api_health`, read-only GitHub tools, report builder) + `/integrations` UI.
- [ ] **P6.1:** LangGraph multi-agent workflow (Supervisor, Log, RAG, Code, Root Cause, Resolution, Report) wired exclusively via `provider_manager`; conditional routing, ToolNode, fallback traces, uncertainty rules.

## P3 — Phase 7 (HITL & Memory), Phase 8 (Playground, Settings & Eval), Phase 9 (Docker & Deploy)

- [ ] **P7.1:** `langgraph-checkpoint-postgres`, `interrupt()` before any write action, `/approvals` decision + resume flow, audit events, similar-incident retrieval memory.
- [ ] **P8.1:** Build `/model-playground` side-by-side comparison UI + rate-limited API (latency, nullable tokens, tool-call/structured-output validity, errors, sample DevOps incident button).
- [ ] **P8.2:** Build LLM Provider Settings UI in `/settings` (live probe button, per-agent model selector, fallback ordering, masked key flags).
- [ ] **P8.3:** Implement `backend/app/llm/model_evaluator.py`, fixed benchmark dataset in `evals/`, stored history in `model_evaluation_*`, and `/agents` trace inspection page.
- [ ] **P9.1:** Full E2E acceptance test, security review (secret scan, SSRF, prompt injection, unapproved-write test), Dockerfiles + full `docker-compose.yml`, separate-platform free-tier deployment guide.

---

## Newly Discovered Bugs, Warnings & Technical Debt

- [ ] **TD-001 (Low):** `backend/tests/test_health.py` emits `StarletteDeprecationWarning: Using httpx with starlette.testclient is deprecated; install httpx2 instead.` Re-evaluate when upgrading FastAPI/Starlette deps.
- [ ] **TD-002 (Low):** `frontend/` uses `eslint@9.39.5` (flagged deprecated by `pnpm`); keep for compatibility with `eslint-config-next@15.5.31` and revisit during future Next.js upgrade.
- [ ] **TD-003 (Env):** Verify `GET /api/v1/health` database connectivity check (`database_status`) once Phase 2 SQLAlchemy session and Docker Desktop Postgres are active.
- [ ] **TD-004 (Env):** `frontend/next-env.d.ts` ignored in `eslint.config.mjs` to avoid generated triple-slash lint error; re-check if Next.js changes template output.

---

## Completed Tasks (Verified)

- [x] **P1.0** — Updated planning docs for Multi-LLM + `backend/`/`frontend/` + free-tier hosted embeddings (Session 1, 2026-12-26).
- [x] **P1.1** — Initialized Git (`main`), created `.gitignore` (Session 1, 2026-12-26).
- [x] **P1.2** — Created `.env.example` and monorepo directories (Session 1, 2026-12-26).
- [x] **P1.3** — Created `infra/docker-compose.yml` & `infra/init-db.sql`; YAML validated (Session 1, 2026-12-26).
- [x] **P1.4** — Scaffolded FastAPI backend (`uv`, Python `3.12.6`); `pytest` (4 passed) & `ruff` (clean) (Session 1, 2026-12-26).
- [x] **P1.5** — Scaffolded Next.js `15.5.31` frontend shell; `typecheck`, `lint`, and `build` (11 routes) passed (Session 1, 2026-12-26).
- [x] **P1.6** — Created synthetic `sample_data/` and `docs/` (`architecture.md`, `multi-llm-architecture.md`, `security-model.md`) (Session 1, 2026-12-26).
- [x] **P1.7** — Verified Phase 1 checks and created permanent memory system (`AGENTS.md`, `CURRENT_STATUS.md`, `TODO.md`, `DEVELOPMENT_LOG.md`) (Session 1, 2026-12-26).
