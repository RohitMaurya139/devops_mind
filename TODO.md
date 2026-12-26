# TODO.md — Prioritized Backlog & Open Issues

> **Last updated:** 2026-12-26 13:41 IST (Session 2 — End-of-Session Handover)
> **Rule:** Keep only verified completed items checked `[x]`. Add newly discovered bugs, warnings, and tech debt here immediately.

---

## P0 — Immediate / Next Coding Slice

- [ ] **Optional hygiene:** Commit Session 2 verified work (Phases 2–6) cleanly to `main` after reviewing `git status`.
- [ ] **Env setup (user action):** Set `POSTGRES_PORT=5433` and update `DATABASE_URL` port to `:5433/` in your local `.env` (local Windows `postgresql-x64-18` occupies `5432`).
- [ ] **P7.1:** `langgraph-checkpoint-postgres`, `interrupt()` before any write action, `/approvals` decision + resume flow, audit events, and approval UI panel.

## P1 — Phase 7 (HITL & Memory) & Phase 8 (Playground, Settings & Eval)

## P3 — Phase 7 (HITL & Memory), Phase 8 (Playground, Settings & Eval), Phase 9 (Docker & Deploy)

- [ ] **P7.1:** `langgraph-checkpoint-postgres`, `interrupt()` before any write action, `/approvals` decision + resume flow, audit events, similar-incident retrieval memory.
- [ ] **P8.1:** Build `/model-playground` side-by-side comparison UI + rate-limited API (latency, nullable tokens, tool-call/structured-output validity, errors, sample DevOps incident button).
- [ ] **P8.2:** Build LLM Provider Settings UI in `/settings` (live probe button, per-agent model selector, fallback ordering, masked key flags).
- [ ] **P8.3:** Implement `backend/app/llm/model_evaluator.py`, fixed benchmark dataset in `evals/`, stored history in `model_evaluation_*`, and `/agents` trace inspection page.
- [ ] **P9.1:** Full E2E acceptance test, security review (secret scan, SSRF, prompt injection, unapproved-write test), Dockerfiles + full `docker-compose.yml`, separate-platform free-tier deployment guide.

---

## Newly Discovered Bugs, Warnings & Technical Debt

- [x] **TD-001 (Low):** Resolved — `httpx2==2.18.2` installed during `P3.1`; `pytest` now passes with `0` warnings.
- [ ] **TD-002 (Low):** `frontend/` uses `eslint@9.39.5` (flagged deprecated by `pnpm`); keep for compatibility with `eslint-config-next@15.5.31` and revisit during future Next.js upgrade.
- [x] **TD-003 (Env):** Verified `GET /api/v1/health` live `SELECT 1` DB connectivity probe (`database_status="connected"` against `127.0.0.1:5433`, `"unavailable"` on unreachable DB).
- [ ] **TD-004 (Env):** `frontend/next-env.d.ts` ignored in `eslint.config.mjs` to avoid generated triple-slash lint error; re-check if Next.js changes template output.
- [ ] **TD-005 (Env):** Local Windows service `postgresql-x64-18` listens on port `5432`, so Docker `devopsmind-postgres` runs on `127.0.0.1:5433->5432/tcp` (documented in `.env.example`).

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
- [x] **P2.1** — Started `pgvector/pgvector:pg16` (`127.0.0.1:5433`), created SQLAlchemy 2.x base/session, 20 ORM models, initial Alembic migration (`9006ce8e857d`), honest DB health probe, and verified `upgrade`→`downgrade`→`upgrade`→`check`, `pytest` (9 passed), and `ruff` (clean) (Session 2, 2026-12-26).
- [x] **P2.2** — Implemented scrypt password hashing, strict HS256 JWT tokens, `get_current_user`, `/api/v1/auth/{mode,register,login,local-dev,me}`, and tests (`pytest` 13 passed, `ruff` clean, live Postgres smoke test passed & cleaned up) (Session 2, 2026-12-26).
- [x] **P2.3** — Implemented user/project-scoped `/api/v1/projects` and `/api/v1/incidents` CRUD + `/events` timeline, secret redaction on incident title/description, filtering/pagination, and tests (`pytest` 16 passed, `ruff` clean, live Postgres smoke test passed & cleaned up) (Session 2, 2026-12-26).
- [x] **P2.4** — Installed `python-multipart`, implemented safe log upload/paste/list/preview/delete (`/api/v1/incidents/{id}/logs`) with extension/MIME/UTF-8/NUL/size checks, path-traversal guard, opaque storage keys, disk secret redaction, and tests (`pytest` 19 passed, `ruff` clean, live Postgres smoke test passed & cleaned up) (Session 2, 2026-12-26).
- [x] **P2.5** — Implemented deterministic Python log parser (`backend/app/services/log_parser.py`), `POST /incidents/{id}/logs/{log_id}/parse` (idempotent `EvidenceItem` creation), `GET /incidents/{id}/evidence`, and tests (`pytest` 23 passed, `ruff` clean, live Postgres smoke test passed with 9 evidence items & cleaned up) (Session 2, 2026-12-26).
- [x] **P2.6** — Implemented idempotent `backend/app/db/seed.py` loading demo user, project, 2 synthetic incidents with stored/parsed logs (`14` evidence items), and 3 `sample_data/` KB `Document` metadata rows (`pytest` 24 passed, live Postgres double-run created all `0`s on run 2) (Session 2, 2026-12-26).
- [x] **P2.7** — Built typed frontend API client, AuthProvider/Guard/Header, and `/login`, `/register`, `/dashboard`, `/incidents`, `/incidents/new`, `/incidents/[id]` pages (`typecheck`, `lint`, and `build` 14 routes passed) (Session 2, 2026-12-26).
- [x] **P3.1** — Installed `langchain-core==1.9.6`, `langchain-google-genai==4.6.1`, `langchain-groq==1.2.1`, `langchain-nvidia-ai-endpoints==1.5.0` via `uv` (no Ollama), inspected verified `model_fields`, confirmed `ruff` clean & `pytest` **24 passed (0 warnings)** (Session 2, 2026-12-26).
- [x] **P3.2** — Implemented centralized `backend/app/llm/` core (`exceptions`, `model_registry`, `model_config`, `llm_factory` w/ `max_retries=0` & gated mock provider, `fallback_handler`, `provider_health`, `provider_manager`) + `tests/test_llm_manager.py` (`pytest` **32 passed, 0 warnings**, `ruff` clean) (Session 2, 2026-12-26).
- [x] **P3.3** — Implemented `/api/v1/llm/{providers,models,providers/{p}/probe,projects/{id}/assignments,projects/{id}/traces}` with zero key leaks, owner scoping (`404`), audit logs, and mocked integration tests (`pytest` **34 passed, 0 warnings**, `ruff` clean, live Postgres smoke test passed) (Session 2, 2026-12-26).
- [x] **P4.1** — Installed `pgvector==0.5.1`, added migration `0002_chunk_vector_fts` (`Vector(768)` + HNSW cosine index + `TSVECTOR` GIN index), implemented `backend/app/embeddings/{embedding_factory,index_guard,service}.py` (Gemini 768d, NVIDIA, gated mock, mismatch guard, re-index state machine), and verified (`pytest` **38 passed, 0 warnings**, `ruff` clean, live Postgres `upgrade`→`downgrade`→`upgrade`→`check` clean) (Session 2, 2026-12-26).
- [x] **P4.2** — Installed `pypdf==6.21.4`, implemented doc-aware chunker (`chunking.py`), ingestion/extraction/re-index service (`ingestion.py`), `/api/v1/knowledge/{documents,documents/paste,documents/{id},projects/{id}/reindex}`, and verified (`pytest` **41 passed, 0 warnings**, `ruff` clean, live Postgres `Vector(768)`+`TSVECTOR` smoke test passed & cleaned up) (Session 2, 2026-12-26).
- [x] **P4.3** — Implemented hybrid RRF retrieval (`retrieval.py` using pgvector `<=>` operator + Postgres FTS), `POST /api/v1/knowledge/search`, `<untrusted_context>` prompt-injection boundary, `/knowledge-base` UI, `Recall@2 = 1.0` eval test (`pytest` **43 passed, 0 warnings**, `ruff` clean, live Postgres smoke test passed, frontend `build` **14 routes**) (Session 2, 2026-12-26).
- [x] **P5.1** — Implemented safe core read-only LangChain tools (`backend/app/ai/tools/{base,core_tools}.py`: `parse_log_file`, `search_logs`, `search_incident_knowledge`, `get_demo_service_metrics`, `generate_incident_report`) with server-side `ToolContext` scoping, truncation, secret redaction, untrusted-data framing, and `AuditEvent` logging (`pytest` **45 passed, 0 warnings**, `ruff` clean) (Session 2, 2026-12-26).
- [x] **P5.2** — Implemented SSRF-safe `check_api_health`, read-only GitHub tools (`external_tools.py`), `/api/v1/integrations` (env-var refs only, zero plaintext tokens), `/integrations` UI, and security tests (`pytest` **48 passed, 0 warnings**, `ruff` clean, live Postgres smoke test passed, frontend `build` **14 routes**) (Session 2, 2026-12-26).
- [x] **P6.1** — Installed `langgraph==1.3.6`, implemented typed `InvestigationState` & conditional `StateGraph` (`backend/app/ai/graph/{state,nodes,workflow}.py`) routed solely via `ProviderManager` with deterministic fallback, grounding guardrails, and persisted findings/reports/runs (`pytest` **51 passed, 0 warnings**, `ruff` clean) (Session 2, 2026-12-26).
- [x] **P6.2** — Implemented `/api/v1/incidents/{id}/{investigations,findings,report}` & `/api/v1/investigations/{run_id}`, wired **Run Investigation**, findings, runs history, and downloadable `.md` report in `/incidents/[id]` (`pytest` **52 passed, 0 warnings**, `ruff` clean, live Postgres smoke test passed, frontend `build` **14 routes**) (Session 2, 2026-12-26).
