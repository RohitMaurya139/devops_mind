# DevOpsMind — Architecture Decisions Log (ADRs)

> Record every significant architectural, technology, security, or scope decision here with date, status, rationale, and trade-offs.

---

## ADR-001: Modular Monolith Architecture
- **Date:** 2026-12-26
- **Status:** Accepted (per `PROJECT_CONTEXT.md`)
- **Decision:** Build DevOpsMind as a modular monolith consisting of one Next.js frontend (`frontend/`) and one FastAPI backend (`backend/`) containing clearly separated AI/LLM/embedding packages (`backend/app/llm/`, `backend/app/embeddings/`, `backend/app/ai/`).
- **Rationale:** Microservices add deployment, networking, memory, and debugging overhead with zero benefit for MVP/V1. Clean module boundaries keep future extraction possible.
- **Consequences:** Single Python runtime and simple local startup; frontend and backend remain cleanly deployable on separate platforms.

## ADR-002: Zero-Budget Policy Using Free-Tier LLM APIs
- **Date:** 2026-12-26
- **Status:** Accepted
- **Decision:** Target ₹0 mandatory spend. Use free-tier cloud LLM APIs (**Google Gemini**, **Groq**, **NVIDIA NIM**) and free-tier hosted embeddings with no paid APIs, paid vector DBs, paid observability SaaS, or mandatory cloud VMs.
- **Rationale:** Developer budget requirement and zero local LLM download burden.
- **Consequences:** Free API quotas and model catalogs change without notice — treat models as configurable, handle `429`/quota exhaustion gracefully, never silently switch to a paid model, and warn users not to send sensitive/confidential production logs to free-tier APIs (which may review/use prompts for product improvement).

## ADR-003: PostgreSQL + pgvector as Unified Store; Redis Optional
- **Date:** 2026-12-26
- **Status:** Accepted
- **Decision:** Use PostgreSQL 16 with `pgvector` for relational data, vector embeddings, PostgreSQL full-text search (for hybrid RAG), LangGraph checkpointing, LLM call traces, and evaluation history. Keep Redis optional behind a Docker Compose profile and out of the MVP critical path.
- **Rationale:** One database container minimizes RAM usage (crucial on 8 GB host), simplifies ACID transactions and tenant/project scoping, and supports both semantic and exact keyword search in SQL.
- **Consequences:** Index tuning lives in Postgres (vector + GIN FTS). Redis can be added later if background queues/caching become necessary.

## ADR-004: Manage Backend with `uv` and Pin Python 3.12
- **Date:** 2026-12-26
- **Status:** Accepted
- **Decision:** Use `uv` (installed: `0.14.0`) to create a project-local Python `3.12` environment in `backend/.venv` instead of using global Anaconda Python `3.14.6`.
- **Rationale:** `PROJECT_CONTEXT.md` specifies Python 3.11 or 3.12. AI/LangChain/LangGraph/Postgres wheels are mature and verified on Python 3.12, whereas Python 3.14 can trigger build or wheel lags on Windows.
- **Consequences:** Clean isolation from Anaconda global packages and reproducible lockfile (`uv.lock`).

## ADR-005: Ollama Local LLM Baseline *(Superseded by ADR-011)*
- **Date:** 2026-12-26
- **Status:** Superseded by ADR-011
- **Decision:** Previously proposed Ollama (`qwen2.5:1.5b` / `llama3.2:1b`) for local CPU inference.
- **Rationale:** Superseded when developer pivoted to free-tier multi-LLM APIs (**Google Gemini**, **Groq**, **NVIDIA NIM**) with no Ollama or local LLM downloads required.

## ADR-006: Separate Embedding Layer — Free-Tier Hosted Default
- **Date:** 2026-12-26
- **Status:** Accepted (updated 2026-12-26)
- **Decision:** Keep embedding generation strictly separate from chat LLM management under `backend/app/embeddings/`. Target **free-tier hosted embeddings** by default:
  1. **Primary:** `GoogleGenerativeAIEmbeddings` (`langchain-google-genai`) with `output_dimensionality=768` (avoids `pgvector`'s 2,000-dimension HNSW limit on `vector` columns; default `gemini-embedding-001` is 3,072 dims).
  2. **Secondary:** `NVIDIAEmbeddings` (`langchain-nvidia-ai-endpoints`, configurable model such as `nvidia/nv-embedqa-e5-v5` or current free-tier catalog model).
  3. **Optional fallback:** Lightweight local model (`all-MiniLM-L6-v2`) only behind an explicit optional dependency extra and config flag.
- **Rationale:** Avoids installing PyTorch locally on the 8 GB RAM Windows host while preserving vector consistency via `embedding_index_metadata`.
- **Consequences:** Switching embedding provider/model or dimension triggers a controlled re-indexing workflow rather than silently mixing incompatible vectors.

## ADR-007: Security-by-Design & Human-in-the-Loop Guardrails
- **Date:** 2026-12-26
- **Status:** Accepted (per `PROJECT_CONTEXT.md`)
- **Decision:**
  - Never expose unrestricted shell/terminal execution or arbitrary filesystem reads to any agent.
  - Enforce strict host allowlists and SSRF protections (blocking link-local, metadata, and unauthorized private IP ranges; revalidating redirects).
  - Treat all logs, runbooks, repo files, and retrieved RAG chunks as **untrusted data**, never instructions.
  - Redact API keys, passwords, tokens, and connection strings before persistence, tracing, or LLM prompting.
  - Frontend never receives provider API keys; settings endpoints return masked presence flags only.
  - Gate every future write/remediation action behind explicit human approval via LangGraph `interrupt()` and record exact approved payloads in `audit_events`.
- **Rationale:** Incident investigation systems ingest untrusted logs and external repo content, creating high prompt-injection and credential-leak risk.
- **Consequences:** Slightly more boilerplate in tool wrappers, offset by strong security guarantees and testable safety invariants.

## ADR-008: Optional Public Portfolio Demo Strategy
- **Date:** 2026-12-26
- **Status:** Accepted
- **Decision:** Local setup is the guaranteed target; `frontend/` and `backend/` may be deployed separately on free tiers when limits permit. Public demo mode may use synthetic incidents and mock tools if API keys/quotas are absent, always clearly labeled.
- **Rationale:** Free cloud tiers change frequently and enforce strict quotas.
- **Consequences:** Honest portfolio presentation with zero ongoing hosting cost.

## ADR-009: Repository Layout — `backend/` and `frontend/`
- **Date:** 2026-12-26
- **Status:** Accepted (updated 2026-12-26 per developer decision)
- **Decision:** Organize the repository with top-level `backend/` and `frontend/` directories:
  - `backend/` — FastAPI backend, Alembic migrations, `app/llm/`, `app/embeddings/`, `app/ai/`, `tests/`
  - `frontend/` — Next.js App Router frontend, TypeScript, Tailwind CSS
  - `infra/` — `docker-compose.yml` and database init SQL
  - `sample_data/` — synthetic logs, runbooks, deployment diffs, past incidents
  - `evals/` — fixed benchmark incident dataset and evaluation runner reports
  - `docs/` — architecture, multi-LLM design, security model, workflow, RAG docs
- **Rationale:** Developer plans to deploy frontend and backend independently on separate platforms; `backend/` + `frontend/` makes root-directory config on hosting platforms immediately clear.
- **Consequences:** Clean platform-independent builds and env separation.

## ADR-010: Documentation-as-Persistent-Memory
- **Date:** 2026-12-26
- **Status:** Accepted (per `PROJECT_CONTEXT.md`)
- **Decision:** Maintain `PROJECT_CONTEXT.md`, `IMPLEMENTATION_PLAN.md`, `DECISIONS.md`, and `CHANGELOG.md` as persistent project memory updated after every substantial task.
- **Rationale:** Seamless continuity across coding sessions without relying on chat history.
- **Consequences:** Every major task includes a doc update as part of its definition of done.

## ADR-011: Centralized Multi-LLM Architecture (Gemini, Groq, NVIDIA NIM)
- **Date:** 2026-12-26
- **Status:** Accepted (supersedes ADR-005)
- **Decision:** Implement a centralized LLM management package at `backend/app/llm/`:
  - `provider_manager.py`, `llm_factory.py`, `model_registry.py`, `model_config.py`, `fallback_handler.py`, `provider_health.py`, `model_evaluator.py`.
  - Official LangChain v1-compatible integrations: `langchain-google-genai` (`>=4.0.0`, explicit `api_key` from `GEMINI_API_KEY`), `langchain-groq` (`>=1.2.0`), and `langchain-nvidia-ai-endpoints` (`>=1.0.0`, default `https://integrate.api.nvidia.com/v1`, configurable `NVIDIA_BASE_URL`).
  - Pass `max_retries=0` to provider SDK clients so `fallback_handler.py` owns retry/backoff/jitter and cross-provider switching without double retries.
  - Capability-gate fallbacks (`supports_tool_calling`, `supports_structured_output`, `supports_streaming`).
  - Never replay side-effecting tool calls after an LLM error.
  - Include a deterministic mock provider strictly for automated tests/offline CI (never consumes real API credits).
  - Record every attempt, fallback switch, latency, and nullable token count in `llm_call_traces`.
- **Rationale:** Eliminates local LLM hardware bottleneck (7.88 GB RAM / CPU-only), enables role-based model selection per agent, adds resilience against free-tier `429` rate limits, and enables side-by-side comparison via `/model-playground` and `model_evaluator.py`.
- **Consequences:** Requires careful error classification, API key hygiene, capability metadata, and mocked unit tests.

## ADR-012: Model Playground & Benchmark Transparency
- **Date:** 2026-12-26
- **Status:** Accepted
- **Decision:** Expose `/model-playground` and `model_evaluator.py` for side-by-side multi-provider testing on prompts and fixed DevOps incidents. Protect playground routes with input validation and rate limiting. Display unavailable metrics (e.g., missing token counts) honestly as `N/A` / unavailable, and never declare a model permanently superior from a single test run.
- **Rationale:** Free-tier providers vary in token reporting, latency, and model availability; portfolio credibility depends on honest, reproducible evaluation.
- **Consequences:** UI and API schemas use nullable metric fields and explicit error/status indicators.
