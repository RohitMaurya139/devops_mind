# Architecture Overview (`docs/architecture.md`)

DevOpsMind uses a **modular monolith** architecture split into two independently deployable top-level directories:

- `backend/` — FastAPI (Python 3.12 via `uv`), Pydantic v2, SQLAlchemy 2.x, Alembic, LangChain, LangGraph, centralized multi-LLM layer (`app/llm/`), and separate embedding layer (`app/embeddings/`).
- `frontend/` — Next.js (App Router), TypeScript, Tailwind CSS.

## Why `backend/` + `frontend/`

Separating frontend and backend at the repository root makes it straightforward to deploy them on different free-tier platforms (e.g., frontend static/serverless host and backend container/Python host) with clean environment variable isolation (`NEXT_PUBLIC_*` contains zero secrets).

## System Components

1. **Web UI (`frontend/`)**
   - Dashboard, Incidents, Incident Detail, Knowledge Base, Agents/Traces, Model Playground (`/model-playground`), Integrations, and Settings (including LLM Provider Settings).
2. **REST API (`backend/app/api/v1/`)**
   - Typed request/response contracts, auth & project scoping, upload validation, rate limiting for `/model-playground`, audit logging, and honest health status (`/api/v1/health`).
3. **Centralized Multi-LLM Layer (`backend/app/llm/`)**
   - Official LangChain integrations for Google Gemini, Groq, and NVIDIA NIM (see [`multi-llm-architecture.md`](./multi-llm-architecture.md)).
4. **Separate Embedding Layer (`backend/app/embeddings/`)**
   - Free-tier hosted embeddings (`GoogleGenerativeAIEmbeddings` with `output_dimensionality=768` or `NVIDIAEmbeddings`), dimension validation, and controlled re-indexing via `embedding_index_metadata`.
5. **Data Layer (`PostgreSQL 16 + pgvector`)**
   - Single ACID database for app records, vector chunks, full-text search (hybrid RAG), LangGraph checkpoints, `llm_call_traces`, and `model_evaluation_*` history.
   - Redis is optional and disabled by default (`infra/docker-compose.yml` `--profile with-redis`).
