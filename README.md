# DevOpsMind

**Multi-LLM Agentic AI-powered DevOps Incident Investigation and Response Platform**

> **Status:** All 9 phases complete (V1 portfolio-ready baseline — Multi-LLM, Hybrid RAG, HITL Approvals, Model Playground, Settings, Evaluator & Traces, E2E Security Suite, Docker & Deploy Guide).
> **Budget Policy:** Zero-budget (target ₹0 mandatory spend) — powered by free-tier APIs (**Google Gemini**, **Groq**, **NVIDIA NIM**) and free-tier hosted embeddings. **No Ollama or local LLM installation required.**

DevOpsMind investigates application incidents using LangChain, LangGraph, hybrid RAG, safe read-only diagnostic tools, human-in-the-loop approvals, and centralized multi-LLM routing with intelligent fallback, side-by-side Model Playground comparison, and benchmark evaluation.

DevOpsMind is an **investigation assistant**, not an autonomous production operator: no unrestricted shell access, no unapproved write/destructive actions, strict secret redaction, and explicit uncertainty when root cause is inconclusive.

---

## Architecture Overview

```mermaid
flowchart TB
    U[Developer / SRE] --> FE["Next.js Frontend (frontend/)<br/>App Router · TypeScript · Tailwind"]
    FE -->|REST /api/v1| BE["FastAPI Backend (backend/)<br/>Pydantic v2 · Auth · Rate Limits"]
    BE --> LG["LangGraph Multi-Agent Workflow<br/>Supervisor · Log · RAG · Code · Root Cause · Resolution · Report"]
    LG --> LLM["Centralized Multi-LLM Layer<br/>(backend/app/llm/)<br/>Registry · Config · Fallback · Health · Eval"]
    LLM --> G[Google Gemini API]
    LLM --> Q[Groq API]
    LLM --> N[NVIDIA NIM API]
    LG --> EMB["Separate Embedding Layer<br/>(backend/app/embeddings/)<br/>Gemini 768-dim / NVIDIA / Optional Local"]
    EMB --> DB[("PostgreSQL 16 + pgvector<br/>App Data · Vectors · FTS · Checkpoints · Traces · Evals")]
    BE --> DB
    LG --> DB
```

---

## Repository Structure

```text
devops_mind/
├── backend/                 # FastAPI backend, Alembic, app/llm/, app/embeddings/, app/ai/, tests/
├── frontend/                # Next.js (App Router) frontend (independently deployable)
├── infra/                   # Docker Compose (Postgres 16 + pgvector, optional Redis)
├── sample_data/             # Synthetic incident logs, runbooks, diffs, post-mortems
├── evals/                   # Fixed evaluation benchmark datasets & reports
├── docs/                    # Architecture, multi-LLM design, security model, deployment
├── PROJECT_CONTEXT.md       # Canonical specification (source of truth)
├── IMPLEMENTATION_PLAN.md   # Phased checklist, status, risks, next tasks
├── DECISIONS.md             # Dated Architecture Decision Records (ADRs)
├── CHANGELOG.md             # Meaningful changes log
└── .env.example             # Environment variable template (placeholders only)
```

---

## Tech Stack

| Layer | Technology |
|---|---|
| **Frontend (`frontend/`)** | Next.js (App Router), TypeScript, Tailwind CSS |
| **Backend (`backend/`)** | Python 3.12 (via `uv`), FastAPI, Pydantic v2, SQLAlchemy 2.x, Alembic, psycopg v3 |
| **Multi-LLM Layer** | LangChain (`langchain-google-genai`, `langchain-groq`, `langchain-nvidia-ai-endpoints`), LangGraph |
| **Embeddings** | Separate abstraction: `GoogleGenerativeAIEmbeddings` (`output_dimensionality=768`) or `NVIDIAEmbeddings` (optional local extra) |
| **Database** | PostgreSQL 16 + `pgvector` (Redis optional via Compose profile) |
| **Observability & Eval** | Postgres `llm_call_traces` + `model_evaluation_*` tables, optional self-hosted Langfuse |

---

## Quick Start

### Prerequisites
- **Python 3.12** managed automatically via [`uv`](https://docs.astral.sh/uv/) (leaves system/Anaconda Python untouched)
- **Node.js 20+** and **pnpm**
- **Docker Desktop** (for local PostgreSQL + `pgvector`)
- Free-tier API keys *(needed in Phase 3+)*:
  - `GEMINI_API_KEY` (Google AI Studio)
  - `GROQ_API_KEY` (Groq Console)
  - `NVIDIA_API_KEY` (NVIDIA Build / API Catalog)

### 1. Configure Environment
```powershell
Copy-Item .env.example .env
# Fill in any free-tier API keys you have (never commit .env)
```

### 2. Start PostgreSQL + pgvector
```powershell
docker compose -f infra/docker-compose.yml up -d
```

### 3. Run Backend (`backend/`)
```powershell
cd backend
uv sync --dev
uv run uvicorn app.main:app --reload --port 8000
```
Health check: `http://localhost:8000/api/v1/health`

### 4. Run Frontend (`frontend/`)
```powershell
cd frontend
pnpm install
pnpm dev
```
Open: `http://localhost:3000`

*(On Windows PowerShell if execution policy blocks `pnpm.ps1`, run `pnpm.cmd` instead.)*

---

## Security & Free-Tier Privacy Notes

- Never commit `.env` or API keys; the frontend never receives provider API keys.
- All logs, documents, and repository content are treated as untrusted input (prompt-injection boundary).
- Secrets/tokens/connection strings are redacted before storage, tracing, or LLM calls.
- **Free-tier privacy warning:** Providers' free API tiers (including Google AI Studio free tier) may review or use submitted prompts to improve their models. Never submit real secrets, PII, or confidential production logs on free tiers.
- No unrestricted shell access or unapproved write actions.

---

## Documentation Index

- [`AGENTS.md`](./AGENTS.md) — Permanent AI development rules (Antigravity & OpenCode).
- [`PROJECT_CONTEXT.md`](./PROJECT_CONTEXT.md) — Canonical specification & constraints.
- [`IMPLEMENTATION_PLAN.md`](./IMPLEMENTATION_PLAN.md) — Structured roadmap, task IDs, dependencies, and acceptance criteria.
- [`CURRENT_STATUS.md`](./CURRENT_STATUS.md) — Verified live project snapshot, blockers, and exact next task.
- [`TODO.md`](./TODO.md) — Prioritized backlog & open bugs/warnings.
- [`DECISIONS.md`](./DECISIONS.md) — Dated Architecture Decision Records (ADRs).
- [`DEVELOPMENT_LOG.md`](./DEVELOPMENT_LOG.md) — Chronological session history.
- [`CHANGELOG.md`](./CHANGELOG.md) — Meaningful change summary.
- [`docs/architecture.md`](./docs/architecture.md) — System architecture overview.
- [`docs/multi-llm-architecture.md`](./docs/multi-llm-architecture.md) — Multi-LLM provider manager, fallback, playground, and embeddings.
- [`docs/security-model.md`](./docs/security-model.md) — Trust boundaries, SSRF, secret redaction, HITL rules.
- [`docs/deployment.md`](./docs/deployment.md) — Local Docker Compose (`full-stack` profile) and separate-platform free-tier deployment guide.
