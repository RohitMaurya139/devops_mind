# Changelog

All meaningful changes to **DevOpsMind** are documented in this file.

## [Unreleased]

### 2026-12-26 — Phase 1: Architecture Pivot & Foundation Setup
- Pivoted architecture from local Ollama to **Multi-LLM free-tier APIs** (**Google Gemini**, **Groq**, **NVIDIA NIM**) with no local LLM downloads required (ADR-011).
- Adopted `backend/` + `frontend/` repository layout for independent deployment on separate platforms (ADR-009).
- Separated embedding abstraction (`backend/app/embeddings/`) targeting free-tier hosted embeddings (`GoogleGenerativeAIEmbeddings` with `output_dimensionality=768`, or `NVIDIAEmbeddings`) with dimension guard & controlled re-indexing (ADR-006).
- Updated `PROJECT_CONTEXT.md`, `DECISIONS.md`, `IMPLEMENTATION_PLAN.md`, and `README.md`.
- Added `.gitignore`, `.env.example`, `infra/docker-compose.yml` (`pgvector/pgvector:pg16` + optional Redis profile), `infra/init-db.sql`, `sample_data/`, `docs/`, `backend/` FastAPI skeleton (`uv` + Python 3.12), and `frontend/` Next.js skeleton.
