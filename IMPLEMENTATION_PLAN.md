# DevOpsMind — Implementation Plan

> **Last updated:** 2026-12-26 22:59 IST (Session 3 — All 9 Phases Completed!)
> **Live verified status:** [`CURRENT_STATUS.md`](./CURRENT_STATUS.md)
> **Prioritized backlog:** [`TODO.md`](./TODO.md)
> **Source of truth:** [`PROJECT_CONTEXT.md`](./PROJECT_CONTEXT.md)
> **Decisions log:** [`DECISIONS.md`](./DECISIONS.md)
> **Status legend:** `Completed` (verified by tests/inspection) · `In Progress` · `Blocked` · `Not Started`

---

## Approved Architectural Baseline

- **Layout:** `backend/` + `frontend/` (independently deployable on separate platforms) — ADR-009.
- **Multi-LLM Providers:** **Google Gemini**, **Groq**, **NVIDIA NIM** via centralized `backend/app/llm/` (**no Ollama / no local LLM downloads**) — ADR-011.
- **Embeddings:** Separate `backend/app/embeddings/` targeting **free-tier hosted embeddings** (`GoogleGenerativeAIEmbeddings` with `output_dimensionality=768`, or `NVIDIAEmbeddings`); optional local extra only behind config — ADR-006.
- **Database:** PostgreSQL 16 + `pgvector` (Redis optional via Compose profile) — ADR-003.
- **Python Environment:** `uv` (`0.14.0`) pinned to CPython `3.12.6` in `backend/.venv` — ADR-004.
- **Cost Policy:** Target ₹0 mandatory spend — free API tiers only; redact secrets and warn on free-tier data privacy.

---

## Phase Summary

| Phase | Name | Milestone | Status |
|---|---|---|---|
| **Phase 1** | Docs, Setup, Architecture & Permanent Memory | Foundation | **Completed** |
| **Phase 2** | Frontend & Backend Foundation | MVP Core | **Completed** |
| **Phase 3** | Centralized Multi-LLM Provider Manager | MVP AI Layer | **Completed** |
| **Phase 4** | Separate Embedding Layer & Advanced RAG | MVP Knowledge | **Completed** |
| **Phase 5** | Safe LangChain Tools & Tool Calling | MVP / V1 Tools | **Completed** |
| **Phase 6** | LangGraph Multi-Agent Workflow | MVP / V1 Orchestration | **Completed** |
| **Phase 7** | Human Approval, Memory & Checkpointing | V1 Safety & State | **Completed** |
| **Phase 8** | Model Playground, Provider Settings, Observability & Eval | V1 Comparison & QA | **Completed** |
| **Phase 9** | End-to-End Testing, Docker & Deployment | V1 Portfolio Release | **Completed** |

---

## Detailed Task Breakdown

### Phase 1 — Setup, Architecture & Permanent Memory *(Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P1.0** | Update planning docs for Multi-LLM | Align `PROJECT_CONTEXT.md`, `DECISIONS.md`, `README.md`, `CHANGELOG.md` with Gemini/Groq/NVIDIA, `backend/`+`frontend/`, and hosted embeddings | None | P0 | Consistent architecture docs | No active Ollama mandate; ADRs updated | Manual doc inspection | **Completed** |
| **P1.1** | Init Git & `.gitignore` | Initialize repo on `main` and ignore secrets/venvs/builds | None | P0 | Clean Git repo | `.env`, `.venv`, `node_modules`, `.next` ignored | `git status --short` | **Completed** |
| **P1.2** | Create `.env.example` & folders | Add safe env template and root directories | P1.1 | P0 | Reproducible config layout | Zero real secrets in `.env.example` | File review | **Completed** |
| **P1.3** | Infra Compose definition | Create `infra/docker-compose.yml` (`pgvector/pgvector:pg16`, optional Redis) & `init-db.sql` | P1.2 | P0 | Local DB ready to launch | Local-only `127.0.0.1:5432`, healthcheck, `vector` + `pg_trgm` SQL | PyYAML validation (daemon currently stopped) | **Completed** |
| **P1.4** | FastAPI backend skeleton | `backend/` with `uv`, Python `3.12.6`, `config.py`, `redact_secrets`, `/api/v1/health`, module stubs | P1.2 | P0 | Bootable tested API skeleton | Honest `not_probed` status; no leaked keys | `pytest` (4 passed), `ruff check .` (clean) | **Completed** |
| **P1.5** | Next.js frontend shell | `frontend/` App Router, TypeScript, Tailwind v4, sidebar nav, typed client, placeholder pages | P1.2 | P0 | Compilable dark-first UI shell | All nav routes exist; health fetch wired | `typecheck`, `lint`, `build` (11 routes) | **Completed** |
| **P1.6** | Synthetic sample data & docs | Add Node.js MongoDB/Postgres logs, runbook, diff, INC-2026-014, `docs/*.md` | P1.2 | P1 | Safe demo/eval corpus | Realistic synthetic data, zero secrets | Manual review | **Completed** |
| **P1.7** | Permanent memory system | Create `AGENTS.md`, `CURRENT_STATUS.md`, `TODO.md`, `DEVELOPMENT_LOG.md` | P1.0–P1.6 | P0 | Cross-session AI memory | Consistent with `prompt.md` and actual code | Cross-file audit | **Completed** |

---

### Phase 2 — Frontend & Backend Foundation *(MVP Core — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P2.1** | DB Session, ORM Models & Alembic | SQLAlchemy 2.x session/base, all core + Multi-LLM config/trace/eval + `embedding_index_metadata` tables, initial migration | P1.3, P1.4 (Docker Desktop running) | P0 | Migrated Postgres schema | `alembic upgrade head` succeeds cleanly on `pgvector:pg16` | Migration smoke + model metadata tests | **Completed** |
| **P2.2** | Auth & Local-Dev Account Mode | `POST /auth/register`, `POST /auth/login`, `GET /auth/me`, password hashing, JWT/session | P2.1 | P1 | Scoped user authentication | Unauthenticated requests rejected; password hashed | Auth API & scoping integration tests | **Completed** |
| **P2.3** | Project & Incident CRUD | Create/list/read/update projects & incidents with user/project scoping | P2.2 | P1 | Persistent incident management | Cross-user access denied; input validated | API CRUD & authorization tests | **Completed** |
| **P2.4** | Safe Log Upload Endpoint | `POST /incidents/{id}/logs` validating extension, MIME, size, content, and redacting secrets | P2.3 | P1 | Safe log ingestion | Rejects invalid/oversized files; secrets stripped | Upload validation + redaction tests | **Completed** |
| **P2.5** | Deterministic Log Parser | Parse timestamps, severity, error signatures, counts, stack traces from raw logs | P2.4 | P1 | Structured log facts before LLM | Extracts errors from `sample_data/logs/*` accurately | Unit tests on MongoDB & Postgres logs | **Completed** |
| **P2.6** | Seed Script | Populate sample project, incidents, logs, runbook, diff, INC-2026-014 | P2.3, P2.5 | P1 | One-command demo data | Idempotent re-runnable seed script | Run twice & verify no duplicates | **Completed** |
| **P2.7** | Core Frontend Pages | Build `/login`, `/register`, `/dashboard`, `/incidents`, `/incidents/new`, `/incidents/[id]` | P2.3, P2.4, P1.5 | P1 | Working end-to-end MVP UI | Loading/empty/error states; form validation; no fake live metrics | `typecheck`, `lint`, `build`, UI smoke | **Completed** |

---

### Phase 3 — Centralized Multi-LLM Provider Manager *(MVP AI Layer — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P3.1** | Add LangChain Provider Deps | Install `langchain-core` 1.x, `langchain-google-genai>=4.0.0`, `langchain-groq>=1.2.0`, `langchain-nvidia-ai-endpoints>=1.0.0` via `uv` | P1.4 | P1 | Clean locked v1 dependencies | Zero version conflicts in `uv.lock` | `uv sync` + import check | **Completed** |
| **P3.2** | Build `backend/app/llm/` Core | Implement `exceptions.py`, `model_registry.py`, `model_config.py`, `llm_factory.py` (`max_retries=0`), `fallback_handler.py`, `provider_health.py`, `provider_manager.py` | P3.1, P2.1 | P1 | Unified multi-LLM manager | Capability-checked fallback; no double retries; no silent paid switch; mock provider for CI | Mocked unit tests for init, errors, rate limits, fallback, tool calling, structured output | **Completed** |
| **P3.3** | LLM Management API | `/api/v1/llm/` endpoints: providers/models list, live connectivity probe, per-agent assignment update, fallback config | P3.2, P2.2 | P1 | Backend-managed LLM config | Never returns raw API keys; never fakes health without probe | API integration tests (mocked probes) | **Completed** |

---

### Phase 4 — Separate Embedding Layer & Advanced RAG *(MVP Knowledge — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P4.1** | Embedding Abstraction & Guard | `backend/app/embeddings/` supporting `GoogleGenerativeAIEmbeddings` (`output_dimensionality=768`), `NVIDIAEmbeddings`, optional local extra + `embedding_index_metadata` | P3.1, P2.1 | P1 | Dimension-safe embedding layer | Refuses silent dimension mismatch; exposes re-index workflow | Mocked unit tests for dimension guard & re-index state | **Completed** |
| **P4.2** | Document Ingestion & Chunking | Validate `.md`, `.txt`, `.log`, `.pdf`; doc-aware chunking preserving stack traces; metadata tagging; delete/re-index | P4.1 | P1 | Searchable pgvector knowledge base | Cross-project isolation; re-index works cleanly | Ingestion & chunking unit/integration tests | **Completed** |
| **P4.3** | Hybrid Retrieval, Citations & UI | Combine pgvector cosine + Postgres FTS + metadata filter + prompt-injection boundary + `/knowledge-base` UI | P4.2, P2.7 | P1 | Cited grounded RAG retrieval | Returns source/chunk IDs & excerpts; says when none found | `Recall@k` eval dataset + API tests | **Completed** |

---

### Phase 5 — Safe LangChain Tools & Tool Calling *(MVP / V1 Tools — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P5.1** | Tool Framework & Read-Only Tools | Typed Pydantic tools with auth, timeouts, truncation, redaction, audit log: `parse_log_file`, `search_logs`, `search_incident_knowledge`, `get_demo_service_metrics`, `generate_incident_report` | P2.5, P4.3 | P2 | Safe core agent toolset | Bounded outputs; demo metrics flagged `simulated: true` | Tool validation, auth & redaction tests | **Completed** |
| **P5.2** | SSRF-Safe Health Check & GitHub Read-Only Tools | `check_api_health` (allowlist + IP/redirect validation), `search_github_repository`, `get_recent_github_commits`, `/integrations` UI | P5.1 | P2 | Controlled external read diagnostics | Blocks non-allowlisted hosts, metadata IPs; GitHub token never exposed | SSRF block & read-only GitHub mocked tests | **Completed** |

---

### Phase 6 — LangGraph Multi-Agent Workflow *(MVP / V1 Orchestration — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P6.1** | Multi-Agent State Graph | Typed state + nodes (`Supervisor`, `Log Analysis`, `RAG`, `Code Analysis`, `Root Cause`, `Resolution`, `Report`) wired solely through `provider_manager` | P3.2, P4.3, P5.1 | P2 | Stateful conditional investigation graph | Zero direct provider imports in nodes; fallback traces saved; never replays side-effecting tools; honest uncertainty | Graph routing, retry/fallback & mocked E2E workflow tests | **Completed** |
| **P6.2** | Investigation API & UI Progress | `POST /incidents/{id}/investigations`, status/events polling, timeline & evidence view in `/incidents/[id]` | P6.1, P2.7 | P2 | End-to-end usable investigations | Persists events, evidence, citations, hypotheses, report | API + UI rendering tests | **Completed** |

---

### Phase 7 — Human Approval, Memory & Checkpointing *(V1 Safety & State — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P7.1** | Postgres Checkpointer & HITL Interrupts | `langgraph-checkpoint-postgres`, `interrupt()` before write actions, `/approvals/{id}/decision`, `/investigations/{run_id}/resume`, audit log | P6.2 | P2 | Resumable safe approval workflow | State survives restart; **unapproved write action never executes** | Persistence, resume & blocked-write tests | **Completed** |
| **P7.2** | Similar-Incident Memory | Retrieve & surface resolved similar incidents during investigations | P7.1, P4.3 | P3 | Cross-incident institutional memory | Scoped to project; cited properly | Retrieval & scoping tests | **Completed** |

---

### Phase 8 — Model Playground, Provider Settings, Observability & Eval *(V1 Comparison & QA — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P8.1** | Model Playground (`/model-playground`) | Side-by-side Gemini/Groq/NVIDIA comparison API (rate-limited) & UI with sample DevOps incident button | P3.3, P1.5 | P2 | Interactive multi-model testbed | Latency, nullable token counts (`N/A`), tool/JSON validity, provider errors; no fabricated metrics | Mocked comparison & rate-limit tests + UI build | **Completed** |
| **P8.2** | LLM Provider Settings (`/settings`) | View providers, masked key flags, live probe button, per-agent model selectors, fallback order | P3.3, P1.5 | P2 | Zero-code model switching UI | Never displays full API keys; health reflects live probe only | API + UI smoke tests | **Completed** |
| **P8.3** | Model Evaluator & Trace UI (`/agents`) | `model_evaluator.py`, fixed benchmark in `evals/`, stored `model_evaluation_*` history, `/agents` trace viewer | P6.2, P3.2 | P2 | Reproducible benchmark history | Doesn't crown a winner from 1 test; tracks grounding/citations/latency/tokens | Mocked evaluator & trace tests | **Completed** |

---

### Phase 9 — End-to-End Testing, Docker & Deployment *(V1 Portfolio Release — Completed)*

| Task ID | Task Name | Description | Dependencies | Priority | Expected Outcome | Acceptance Criteria | Testing Requirements | Status |
|---|---|---|---|---|---|---|---|---|
| **P9.1** | E2E Acceptance & Security Suite | Full synthetic Node.js incident test, prompt-injection tests, secret scan, upload fuzzing, SSRF audit | P7.1, P8.1–P8.3 | P2 | Verified safe MVP/V1 | All security invariants & acceptance criteria green | Automated backend/frontend test suites | **Completed** |
| **P9.2** | Dockerfiles & Deployment Guide | Backend/frontend Dockerfiles, full Compose stack, optional separate-platform free-tier deploy guide | P9.1 | P3 | One-command local & documented cloud deploy | Clean fresh start using `README.md` commands | Container build & smoke test | **Completed** |
