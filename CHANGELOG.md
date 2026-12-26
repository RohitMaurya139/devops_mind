# Changelog

All meaningful changes to **DevOpsMind** are documented in this file.

## [Unreleased]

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
