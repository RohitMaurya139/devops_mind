# DevOpsMind — Local Docker & Separate-Platform Deployment Guide

DevOpsMind uses a top-level `backend/` (FastAPI + Python 3.12 + `uv`) and `frontend/` (Next.js App Router + `pnpm`) layout so both services can run locally via Docker Compose or deploy independently on separate platforms (ADR-009).

> **Zero-Budget & Privacy Note:** No Ollama or local LLM downloads are required. Free cloud API tiers (Gemini, Groq, NVIDIA NIM) change quotas and model catalogs over time — always verify current free-tier limits before deploying publicly, and never submit confidential production logs or PII to free API tiers.

---

## 1. Local Development (DB in Docker, Apps Native)

Best for day-to-day coding and hot reload:

```powershell
# 1. Start PostgreSQL 16 + pgvector
docker compose -f infra/docker-compose.yml up -d
# (If local Postgres occupies 5432, set POSTGRES_PORT=5433 and update DATABASE_URL port to :5433/ in .env)

# 2. Backend (runs migrations + optional synthetic seed)
cd backend
uv sync --dev
uv run alembic upgrade head
uv run python -m app.db.seed   # optional idempotent [DEMO] sample data
uv run uvicorn app.main:app --reload --port 8000

# 3. Frontend (new terminal)
cd frontend
pnpm install                   # use pnpm.cmd if PowerShell blocks pnpm.ps1
pnpm dev
```

Open:
- Frontend: `http://localhost:3000`
- Backend health check: `http://localhost:8000/api/v1/health`
- FastAPI OpenAPI docs: `http://localhost:8000/docs`

---

## 2. Full-Stack Local Docker Compose (`full-stack` profile)

Runs PostgreSQL + `pgvector`, FastAPI backend (auto-runs `alembic upgrade head` on startup), and Next.js frontend in containers bound to `127.0.0.1`:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml --profile full-stack up --build -d
```

To include optional Redis:

```powershell
docker compose --env-file .env -f infra/docker-compose.yml --profile full-stack --profile with-redis up --build -d
```

Stop services (keeping DB volume):

```powershell
docker compose -f infra/docker-compose.yml --profile full-stack down
```

---

## 3. Optional Separate-Platform Free-Tier Deployment

Verify current free-tier quotas, sleep policies, and Postgres `pgvector` support before deploying — free tiers change without notice.

### Database (`PostgreSQL 16 + pgvector`)
- Choose a free-tier Postgres host that supports the `vector` (`pgvector`) and `pg_trgm` extensions.
- Run migrations from `backend/`: `alembic upgrade head`.
- Note: LangGraph `PostgresSaver` auto-creates checkpoint tables on first investigation run.

### Backend (`backend/` directory)
- Root directory: `backend/`
- Build method: `backend/Dockerfile` (or native Python 3.12 with `uv sync --frozen --no-dev` and `uvicorn app.main:app --host 0.0.0.0 --port $PORT`).
- Required env vars (backend-only secrets — **never** expose to frontend):
  - `APP_ENV=production`
  - `LOCAL_DEV_AUTH_MODE=false` *(blocks `/api/v1/auth/local-dev` in production)*
  - `SECRET_KEY=<strong random 32+ byte secret>`
  - `DATABASE_URL=postgresql+psycopg://...`
  - `CORS_ORIGINS=https://<your-frontend-origin>`
  - Any free-tier API keys: `GEMINI_API_KEY`, `GROQ_API_KEY`, `NVIDIA_API_KEY`
  - Optional: `HEALTH_CHECK_ALLOWLIST=api.example.com` (empty disables outbound health checks)
  - Optional: `PLAYGROUND_RATE_LIMIT_PER_MIN=10`

### Frontend (`frontend/` directory)
- Root directory: `frontend/`
- Build command: `pnpm install --frozen-lockfile && pnpm run build`
- Start command: `pnpm start` (or `frontend/Dockerfile`).
- Public env var **only** (never add provider API keys to `NEXT_PUBLIC_*`):
  - `NEXT_PUBLIC_API_BASE_URL=https://<your-backend-origin>`

---

## 4. Security Checklist Before Public Hosting

1. Set `APP_ENV=production` and `LOCAL_DEV_AUTH_MODE=false`.
2. Replace `SECRET_KEY` with a strong randomly generated value.
3. Restrict `CORS_ORIGINS` to your exact frontend domain (no `*`).
4. Keep `LLM_ALLOW_MOCK_PROVIDER=false` unless running an explicitly labeled offline demo.
5. Keep `HEALTH_CHECK_ALLOWLIST` empty or scoped to safe public hosts only (SSRF guard stays active).
6. Never commit `.env` or paste real production secrets/logs into free-tier LLM endpoints.
