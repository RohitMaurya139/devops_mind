# Changelog

All meaningful changes to **DevOpsMind** are documented in this file.

## [Unreleased]

### 2026-12-26 — Phase 9 (`P9.2`): Dockerfiles, Full Compose Stack & Deployment Guide (All 9 Phases Complete!)
- Added non-root `backend/Dockerfile` (Python `3.12-slim`, `uv:0.14.0` matching `uv.lock`, auto `alembic upgrade head`, healthcheck) and `backend/.dockerignore`.
- Added multi-stage non-root `frontend/Dockerfile` (`node:22-alpine`, `pnpm@10.17.1`, public `NEXT_PUBLIC_API_BASE_URL` build arg only, healthcheck) and `frontend/.dockerignore`.
- Extended `infra/docker-compose.yml` with `full-stack` profile (`backend` + `frontend` bound to `127.0.0.1` + `devopsmind_uploads` volume), keeping `db` as the fast default.
- Added `docs/deployment.md` (local native, full-stack Compose, separate-platform free-tier cloud deployment, security checklist) and refreshed `README.md`.
- Verified `docker compose -f infra/docker-compose.yml --profile full-stack config --quiet` (`DOCKER_COMPOSE_CONFIG_OK`), PyYAML validation, and static secret scan.

### 2026-12-26 — Phase 9 (`P9.1`): E2E Acceptance & Security Regression Suite
- Added `backend/tests/test_e2e_acceptance_and_security.py` verifying the full synthetic Node.js MongoDB timeout lifecycle offline (KB ingestion, resolved similar-incident memory, log upload & parse, LangGraph workflow, HITL `interrupt()`/`reject`/`resume`, blocked unapproved write, persistence, cross-user `404` isolation).
- Added security regressions for upload fuzzing (disguised HTML, binary NUL bytes, oversized `413`, path-traversal neutralization), raw GitHub token rejection (`422`), SSRF IP/scheme/credential/allowlist blocks, `<untrusted_context>` prompt-injection framing, static secret-leak scan across source/docs/sample data, and architectural import audit (zero `langchain_ollama`, zero direct LLM SDKs in `backend/app/ai/`).
- Verified with `uv run --no-sync ruff check .` (clean) and `uv run --no-sync pytest` (**64 passed in 14.25s, 0 warnings**).

### 2026-12-26 — Phase 8 (`P8.3`): Model Evaluator, Benchmark Suite & `/agents` Viewer (Phase 8 Complete)
- Added fixed versioned synthetic benchmark suite `evals/incidents_benchmark_v1.json` (`v1.0.0`, 3 cases including an insufficient-evidence case).
- Implemented `backend/app/llm/model_evaluator.py` routed strictly through `ProviderManager` with deterministic rubric scoring (classification, log quality, cautious reasoning, citation grounding penalizing hallucinations), honest nullable tokens/latency, and persistence in `model_evaluation_runs`/`model_evaluation_results`.
- Added `GET /api/v1/llm/evaluations/suite`, rate-limited `POST /api/v1/llm/projects/{project_id}/evaluations`, `GET /api/v1/llm/projects/{project_id}/evaluations`, and `GET /api/v1/llm/projects/{project_id}/evaluations/{run_id}` (`401`/`404` owner isolation).
- Replaced `frontend/src/app/agents/page.tsx` placeholder with the live **Agents, Execution Traces & Evaluations** UI (all 14 frontend routes are now live — zero placeholders remain!).
- Verified with `backend/tests/test_model_evaluator.py` (**61 passed, 0 warnings**), `ruff` clean, live Postgres `SMOKE_P83_OK` (`127.0.0.1:5433`), and frontend `typecheck`/`lint`/`build` (14 routes, `/agents` at `3.87 kB`).

### 2026-12-26 — Phase 8 (`P8.2`): LLM Provider Settings UI (`/settings`)
- Added typed `probeLLMProvider`, `listProjectAssignments`, and `updateProjectAssignment` helpers in `frontend/src/lib/api/client.ts`.
- Replaced `frontend/src/app/settings/page.tsx` placeholder with the live **Settings & LLM Provider Configuration** UI: masked key presence flags (`Key configured` / `Not set`), honest `not_probed` default with explicit **Probe Connectivity** button per provider, per-agent primary provider/model/temperature selectors with provenance badges (`database`/`env`/`default`), and add/reorder/remove fallback chain controls.
- Verified frontend `typecheck`, `lint` (0 errors/warnings), and `build` (**14 routes**, `/settings` at `7.12 kB`).

### 2026-12-26 — Phase 8 (`P8.1`): Model Playground (`/model-playground`)
- Added thread-safe sliding-window rate limiter (`backend/app/services/playground_rate_limit.py`) enforcing `PLAYGROUND_RATE_LIMIT_PER_MIN` (`429` + `Retry-After`).
- Added `GET /api/v1/llm/playground/sample-incident` and `POST /api/v1/llm/playground/compare` (`backend/app/api/v1/llm.py`, `backend/app/schemas/llm.py`) supporting `text`, `structured`, and `tool_calling` modes across 1–4 selected models without silent fallback, redacting secrets before outbound calls, returning honest nullable token counts (`None` → `N/A`), and recording `LLMCallTrace(source="playground")`.
- Replaced `frontend/src/app/model-playground/page.tsx` placeholder with the live side-by-side comparison UI (model slots, configured badges, evaluation mode toggle, temperature slider, sample incident button, privacy warning, and honest metric cards).
- Verified with `backend/tests/test_playground.py` (**59 passed, 0 warnings**), `ruff` clean, and frontend `typecheck`/`lint`/`build` (14 routes, `/model-playground` at `3.81 kB`).

### 2026-12-26 — Phase 7 (`P7.2`): Similar-Incident Retrieval Memory (Phase 7 Complete)
- Added `backend/app/services/similar_incidents.py` combining strictly project-scoped resolved/closed `Incident` records (ranked by service/environment match + token overlap over incident text, findings, and evidence) with indexed `past_incident` KB documents via hybrid RAG.
- Enforced secret redaction, honest empty results, `<untrusted_similar_incidents>` prompt-injection boundary, and graceful `EmbeddingIndexMismatchError` fallback (keeps resolved-incident memory working while reporting the index warning).
- Added `GET /api/v1/incidents/{incident_id}/similar?limit=5` (`401`/`404` owner isolation) and wired similar-incident citations into LangGraph `retrieve_runbooks` / `synthesize_hypotheses`.
- Added the **Similar Past Incidents** panel to `/incidents/[id]` with citation labels, scores, matched signals, and clickable links to historical incidents.
- Verified with `backend/tests/test_similar_incidents.py` (**57 passed, 0 warnings**), live Postgres `SMOKE_P72_OK` (`127.0.0.1:5433`), `ruff` clean, and frontend `typecheck`/`lint`/`build` (14 routes).

### 2026-12-26 — Phase 7 (`P7.1`): Postgres Checkpointer, HITL Approval `interrupt()` & Resume Flow
- Installed `langgraph-checkpoint-postgres==3.3.0` (`psycopg-pool==3.3.4`) and added `backend/app/ai/graph/checkpointer.py` (SQLAlchemy URL normalization + idempotent `PostgresSaver.setup()`).
- Updated LangGraph workflow (`state.py`, `nodes.py`, `workflow.py`) with idempotent `create_approval_request` node before `human_approval_gate` (`interrupt()` / `Command(resume=...)`), pre-invoke DB decision verification to prevent checkpoint poisoning, read-only safety default (zero automatic write execution), and immutable `ApprovalRequest.action_payload` audit trail.
- Added owner-scoped routes: `GET /api/v1/incidents/{id}/approvals`, `POST /api/v1/approvals/{id}/decision`, and `POST /api/v1/investigations/{run_id}/resume` (`409` on pending resume or double decision, `404` cross-user isolation), plus optional `proposed_action` on `POST /incidents/{id}/investigations`.
- Added the **Human Approvals** panel on `/incidents/[id]` (`frontend/src/app/incidents/[id]/page.tsx`) with payload preview, reviewer note, Approve/Reject buttons, and Resume Investigation trigger.
- Verified with `backend/tests/test_approvals_hitl.py` (**55 passed, 0 warnings**), live cross-connection `PostgresSaver` smoke test on `127.0.0.1:5433`, `ruff` clean, and frontend `typecheck`/`lint`/`build` (14 routes).

### 2026-12-26 — Phase 6 (`P6.2`): Investigation API & `/incidents/[id]` UI (Phase 6 Complete)
- Added owner-scoped investigation routes (`POST/GET /incidents/{id}/investigations`, `GET /investigations/{run_id}`, `GET /incidents/{id}/findings`, `GET /incidents/{id}/report`).
- Upgraded `/incidents/[id]` with **Run Investigation** action, honest `llm_mode` / assessment summary, run history, findings cards, and Markdown report viewer with `.md` download.
- Verified with mocked API integration tests (`backend/tests/test_investigations_api.py`, **52 passed, 0 warnings**), live Postgres smoke test, and frontend `build` (14 routes).

### 2026-12-26 — Phase 6 (`P6.1`): LangGraph Multi-Agent Investigation Workflow
- Installed `langgraph==1.3.6` and built typed `InvestigationState` + conditional `StateGraph` (`backend/app/ai/graph/{state,nodes,workflow}.py`) routed exclusively through `ProviderManager` (zero direct provider SDK imports).
- Added deterministic fallback when LLMs are unconfigured/exhausted, grounding guardrails (`likely`/`possible`/`inconclusive`, never `"confirmed"`), conditional external GitHub/health branch, approval-needed detection, and persistence for `Finding`, `Report`, `WorkflowRun`, `IncidentEvent`, and `LLMCallTrace`.
- Verified with mocked E2E workflow tests (`backend/tests/test_investigation_graph.py`, **51 passed, 0 warnings**).

### 2026-12-26 — Phase 5 (`P5.2`): SSRF-Safe Health Check, Read-Only GitHub Tools & `/integrations` UI (Phase 5 Complete)
- Added SSRF-safe `check_api_health` (allowlist, DNS/IP blocking for metadata/private/loopback, `follow_redirects=False`) and read-only GitHub tools (`get_recent_github_commits`, `search_github_repository`) under `backend/app/ai/tools/external_tools.py`.
- Added `/api/v1/integrations/{allowlist,,github/connect,{id}}` (stores env-var refs only, rejects raw tokens) and built `/integrations` UI page.
- Verified with SSRF/token-leak security tests (`backend/tests/test_external_tools.py`, **48 passed, 0 warnings**), live Postgres smoke test, and frontend `build` (14 routes).

### 2026-12-26 — Phase 5 (`P5.1`): Safe Core Read-Only LangChain Tools
- Added `ToolContext` scoping, truncation, secret redaction, `<untrusted_*>` framing, and `AuditEvent` logging (`backend/app/ai/tools/base.py`).
- Added 5 typed read-only LangChain `StructuredTool`s (`backend/app/ai/tools/core_tools.py`): `parse_log_file`, `search_logs`, `search_incident_knowledge`, `get_demo_service_metrics` (`simulated: true`), and `generate_incident_report` (uncertainty labels + human-approval notice).
- Verified with unit & security tests (`backend/tests/test_tools.py`, **45 passed, 0 warnings**).

### 2026-12-26 — Phase 4 (`P4.3`): Hybrid RAG, Citations & `/knowledge-base` UI (Phase 4 Complete)
- Implemented project-scoped hybrid RRF retrieval (`backend/app/embeddings/retrieval.py`) combining pgvector `<=>` cosine distance + PostgreSQL FTS (`websearch_to_tsquery` + `ts_rank` + exact-match `ILIKE`), metadata filters, `fts_only` fallback, honest empty results, and `<untrusted_context>` prompt-injection framing.
- Added `POST /api/v1/knowledge/search` and built the live `/knowledge-base` frontend page (upload/paste/list/delete, re-index, cited search).
- Verified `Recall@2 = 1.0` on `sample_data/` (`backend/tests/test_hybrid_rag.py`, **43 passed, 0 warnings**), live Postgres `<=>` search smoke test, and frontend `build` (14 routes).

### 2026-12-26 — Phase 4 (`P4.2`): Document Ingestion & Doc-Aware Chunking
- Added `pypdf==6.21.4` for PDF extraction alongside `.md`, `.txt`, and `.log` ingestion.
- Added doc-aware chunker (`backend/app/embeddings/chunking.py`) preserving headings, fenced code blocks, and stack traces with bounded overlap.
- Added `/api/v1/knowledge/{documents,documents/paste,documents/{id},projects/{id}/reindex}` with secret redaction, graceful FTS-only storage when embeddings are unconfigured, `409` mismatch protection, and cross-user `404` isolation.
- Verified with tests (`backend/tests/test_knowledge_ingestion.py`, **41 passed, 0 warnings**) and live Postgres `Vector(768)`+`TSVECTOR` smoke test.

### 2026-12-26 — Phase 4 (`P4.1`): Separate Embedding Layer & Dimension Guard
- Added `pgvector==0.5.1` and Alembic migration `0002_chunk_vector_fts` adding `document_chunks.embedding vector(768)` (HNSW cosine index) and `document_chunks.search_vector tsvector` (GIN index).
- Implemented `backend/app/embeddings/` (`embedding_factory.py`, `index_guard.py`, `service.py`) targeting free-tier hosted embeddings (`GoogleGenerativeAIEmbeddings` `output_dimensionality=768`, `NVIDIAEmbeddings`), refusing silent dimension/model mismatches, and managing controlled re-indexing states (`active`/`reindexing`/`stale`).
- Verified with mocked unit tests (`backend/tests/test_embeddings.py`, **38 passed, 0 warnings**) and live Postgres migration round-trip (`alembic check` clean).

### 2026-12-26 — Phase 3 (`P3.3`): LLM Management API (Phase 3 Complete)
- Added `/api/v1/llm/{providers,models,providers/{provider}/probe,projects/{project_id}/assignments,projects/{project_id}/traces}` (`backend/app/api/v1/llm.py`, `backend/app/schemas/llm.py`).
- Enforced zero raw API key leaks, honest `not_probed` defaults, explicit live probe auditing, cross-user `404` isolation, and provenance reporting (`database`/`env`/`default`).
- Verified with mocked integration tests (`backend/tests/test_llm_api.py`, **34 passed, 0 warnings**) and live Postgres smoke test.

### 2026-12-26 — Phase 3 (`P3.2`): Centralized Multi-LLM Core
- Implemented `backend/app/llm/` (`exceptions.py`, `model_registry.py`, `model_config.py`, `llm_factory.py` with `max_retries=0` and gated `MockDeterministicChatModel`, `fallback_handler.py`, `provider_health.py`, `provider_manager.py`).
- Enforced capability-checked cross-provider fallback, exponential backoff with jitter on retryable errors only, immediate fallback on auth/not-configured errors, honest nullable token counts, secret-redacted `llm_call_traces` persistence, and explicit live probes.
- Verified with mocked unit tests (`backend/tests/test_llm_manager.py`, **32 passed, 0 warnings**, zero API spend).

### 2026-12-26 — Phase 3 (`P3.1`): Multi-LLM LangChain Dependencies
- Added `langchain-core==1.9.6`, `langchain-google-genai==4.6.1`, `langchain-groq==1.2.1`, and `langchain-nvidia-ai-endpoints==1.5.0` via `uv` (zero Ollama dependencies).
- Verified imports, exact provider `model_fields`, clean `ruff`, and `24 passed (0 warnings)` in `pytest` (`httpx2` resolved `TD-001`).

### 2026-12-26 — Phase 2 (`P2.7`): Core Frontend Pages (Phase 2 Complete)
- Expanded typed API client (`frontend/src/lib/api/client.ts`) and added `AuthProvider`, `AuthGuard`, and `AppShellHeader`.
- Implemented `/login` (with dynamic Local Dev Account mode), `/register`, `/dashboard` (live database counts & severity breakdown — zero fake metrics), `/incidents` (filterable list), `/incidents/new` (optional paste/upload + auto-parse + free-tier privacy warning), and `/incidents/[id]` (status transitions, log upload/paste/preview/parse/delete, evidence & timeline panels).
- Verified `typecheck`, `lint`, and `build` (14 routes compiled cleanly).

### 2026-12-26 — Phase 2 (`P2.6`): Idempotent Seed Script
- Added `backend/app/db/seed.py` (refuses to run in `production`) loading clearly labeled synthetic demo user, project, 2 incidents with stored/parsed logs (`14` evidence items), and 3 KB `Document` metadata rows from `sample_data/`.
- Verified idempotency via `backend/tests/test_seed.py` (24 total backend tests passing) and double-run against live Postgres (`0` created on second run).

### 2026-12-26 — Phase 2 (`P2.5`): Deterministic Log Parser & Evidence API
- Added pure Python log parser (`backend/app/services/log_parser.py`) extracting timestamps, severity counts, services, HTTP status codes, recurring normalized error signatures, Node.js/Python stack traces, and operational signals with bounded sizes and secret redaction.
- Added `POST /api/v1/incidents/{id}/logs/{log_id}/parse` (idempotent `EvidenceItem` persistence + `LogFile.parsed_status` update) and `GET /api/v1/incidents/{id}/evidence`.
- Verified against both synthetic `sample_data/logs/*` fixtures (`backend/tests/test_log_parser.py`, 23 total backend tests passing) and live Postgres smoke test (`9` evidence items).

### 2026-12-26 — Phase 2 (`P2.4`): Safe Log Upload Endpoint
- Added `python-multipart>=0.0.12,<1.0.0` for multipart uploads.
- Added safe log storage service (`backend/app/services/log_storage.py`), schemas (`backend/app/schemas/log_file.py`), and scoped routes (`POST /incidents/{id}/logs`, `POST /incidents/{id}/logs/paste`, `GET /incidents/{id}/logs`, `GET/DELETE /incidents/{id}/logs/{log_id}`).
- Enforced extension/MIME/UTF-8/NUL-byte/size validation, path-traversal-proof opaque storage paths, secret redaction before disk write, bounded previews, and cross-user `404` isolation.
- Verified with security/integration tests (`backend/tests/test_logs.py`, 19 total backend tests passing) and live Postgres smoke test.

### 2026-12-26 — Phase 2 (`P2.3`): Project & Incident CRUD APIs
- Added user- and project-scoped `/api/v1/projects` and `/api/v1/incidents` CRUD endpoints plus `GET /api/v1/incidents/{id}/events` (`backend/app/api/v1/{projects,incidents}.py`, `backend/app/schemas/{project,incident}.py`).
- Enforced `404` cross-user isolation, `409` per-user duplicate project name protection, filtering/pagination, `redact_secrets()` on incident title/description, `IncidentEvent` timeline logging, and `AuditEvent` records.
- Verified with integration tests (`backend/tests/test_projects_incidents.py`, 16 total backend tests passing) and live Postgres smoke test.

### 2026-12-26 — Phase 2 (`P2.2`): Auth & Local-Dev Account Mode
- Added stdlib-based `scrypt` password hashing, strict HS256 JWT validation (rejects `alg: none`, tampering, wrong issuer, expiry), and `get_current_user` dependency (`backend/app/core/security.py`).
- Added `/api/v1/auth/mode`, `/register` (creates starter project + safe audit event), `/login`, `/local-dev` (strictly restricted to `development`/`test`), and `/me` (`backend/app/api/v1/auth.py`, `backend/app/schemas/auth.py`).
- Verified with unit/integration tests (`backend/tests/test_auth.py`, 13 total backend tests passing) and live Postgres smoke test.

### 2026-12-26 — Phase 2 (`P2.1`): Database Foundation & Initial Migration
- Added SQLAlchemy 2.x declarative base, portable `JSONType` (`JSONB` on Postgres / `JSON` on SQLite), engine/session factory, and `check_database_connection()` helper (`backend/app/db/`).
- Defined all 20 domain, knowledge, and Multi-LLM/evaluation ORM models (`backend/app/models/{core,knowledge,llm}.py`), deferring `document_chunks` vector column to Phase 4 and storing zero plaintext API keys in `llm_provider_configs`.
- Configured Alembic (`backend/alembic.ini`, `backend/alembic/env.py`) and generated/verified initial migration `9006ce8e857d` on live `pgvector/pgvector:pg16` (`upgrade` → `downgrade` → `upgrade` → `check`).
- Wired live honest `SELECT 1` DB status probe into `GET /api/v1/health` and added offline SQLite ORM/constraint tests (`backend/tests/test_db_models.py`).
- Documented `POSTGRES_PORT=5433` option in `.env.example` and fixed minor stale docs (`README.md`, `PROJECT_CONTEXT.md`, `CURRENT_STATUS.md`, `TODO.md`).

### 2026-12-26 — Phase 1: Architecture Pivot & Foundation Setup
- Pivoted architecture from local Ollama to **Multi-LLM free-tier APIs** (**Google Gemini**, **Groq**, **NVIDIA NIM**) with no local LLM downloads required (ADR-011).
- Adopted `backend/` + `frontend/` repository layout for independent deployment on separate platforms (ADR-009).
- Separated embedding abstraction (`backend/app/embeddings/`) targeting free-tier hosted embeddings (`GoogleGenerativeAIEmbeddings` with `output_dimensionality=768`, or `NVIDIAEmbeddings`) with dimension guard & controlled re-indexing (ADR-006).
- Updated `PROJECT_CONTEXT.md`, `DECISIONS.md`, `IMPLEMENTATION_PLAN.md`, and `README.md`.
- Added `.gitignore`, `.env.example`, `infra/docker-compose.yml` (`pgvector/pgvector:pg16` + optional Redis profile), `infra/init-db.sql`, `sample_data/`, `docs/`, `backend/` FastAPI skeleton (`uv` + Python 3.12), and `frontend/` Next.js skeleton.
