# Security Model (`docs/security-model.md`)

DevOpsMind is an **investigation assistant**, not an autonomous production operator.

## Core Security Invariants

1. **No Unrestricted Shell or Filesystem Access:** No agent may run arbitrary shell commands or read arbitrary local files.
2. **Human-in-the-Loop for All Write Actions:** Future remediation/write actions require explicit human approval via LangGraph `interrupt()`. Unapproved write actions must never execute.
3. **API Key Protection:**
   - Provider keys (`GEMINI_API_KEY`, `GROQ_API_KEY`, `NVIDIA_API_KEY`) live only in backend environment variables or encrypted secret references — never in `NEXT_PUBLIC_*`, API responses, traces, or LLM prompts.
   - `GET /api/v1/health` and Settings endpoints expose masked presence booleans only.
4. **Secret Redaction:** `backend/app/core/logging.py` strips common API keys (`AIza...`, `gsk_...`, `nvapi-...`, `ghp_...`), bearer tokens, password fields, and DSN credentials before storage or outbound LLM calls.
5. **Prompt-Injection Boundaries:** Logs, uploaded documents, retrieved RAG chunks, and inspected repository files are treated strictly as **untrusted data**, never instructions.
6. **SSRF Protection:** Read-only `check_api_health` tool (Phase 5) uses explicit host allowlists (`HEALTH_CHECK_ALLOWLIST`), blocks link-local/metadata/unauthorized private IPs, and validates redirects.
7. **Rate Limits & Input Validation:** Upload extension/MIME/size caps and `/model-playground` per-minute rate limits (`PLAYGROUND_RATE_LIMIT_PER_MIN`).
8. **Fallback Safety:** `fallback_handler.py` never replays side-effecting tool calls after an LLM failure and never silently switches to a paid model.
