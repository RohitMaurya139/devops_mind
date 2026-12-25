# Multi-LLM Architecture (`docs/multi-llm-architecture.md`)

DevOpsMind routes every AI call through `backend/app/llm/` so agents never depend on a single provider or import provider SDKs directly. **No Ollama or local LLM downloads are required.**

## Supported Free-Tier Providers

| Provider | Package | Env Key | Endpoint Notes |
|---|---|---|---|
| **Google Gemini** | `langchain-google-genai>=4.0.0` | `GEMINI_API_KEY` | Unified `google-genai` SDK; pass `api_key` explicitly (`GOOGLE_API_KEY` otherwise takes precedence). |
| **Groq** | `langchain-groq>=1.2.0` | `GROQ_API_KEY` | Official Groq Cloud endpoint. Supports `reasoning_format` for reasoning models. |
| **NVIDIA NIM** | `langchain-nvidia-ai-endpoints>=1.0.0` | `NVIDIA_API_KEY` | Defaults to `https://integrate.api.nvidia.com/v1` (overridable via `NVIDIA_BASE_URL`). |
| **Mock (Tests/CI)** | Internal deterministic stub | `LLM_ALLOW_MOCK_PROVIDER` | Never used silently in production; avoids burning free-tier quotas during automated tests. |

## Planned Modules (`backend/app/llm/`)

- `model_registry.py` — Configurable model catalog with capability flags (`supports_tool_calling`, `supports_structured_output`, `supports_streaming`, context window, free-tier availability notes).
- `model_config.py` — Per-agent role bindings (`supervisor`, `log_analysis`, `rag`, `code_analysis`, `root_cause`, `resolution`, `report`) loaded from defaults, env overrides, and DB settings.
- `llm_factory.py` — Builds LangChain chat clients with `max_retries=0` so retry/fallback logic runs exclusively in `fallback_handler.py`.
- `fallback_handler.py` — Classifies errors (retryable vs non-retryable), applies exponential backoff + jitter, switches only to capability-compatible configured providers, never replays side-effecting tools, and records every attempt in `llm_call_traces`.
- `provider_health.py` — Performs explicit, bounded live connectivity probes (never fakes health).
- `provider_manager.py` — Unified facade called by LangGraph nodes, `/model-playground`, and API routes.
- `model_evaluator.py` — Runs fixed sample incidents across models and stores historical metrics (nullable token counts when omitted by a provider).

## Separate Embedding Strategy (`backend/app/embeddings/`)

Embeddings are isolated from chat LLMs:
- Default: `GoogleGenerativeAIEmbeddings` with `output_dimensionality=768` (stays under `pgvector`'s 2,000-dimension HNSW limit for `vector` columns; default `gemini-embedding-001` is 3,072 dims).
- Alternative: `NVIDIAEmbeddings` (`nvidia/nv-embedqa-e5-v5` or current catalog model).
- Optional: lightweight local model behind explicit config/dependency extra.
- `embedding_index_metadata` tracks active provider/model/dimensions and gates controlled re-indexing when changed.

## Data Privacy Warning

Free API tiers (including Google AI Studio's free tier) may review or use submitted prompts to improve provider models. DevOpsMind redacts common secrets before outbound calls, and users must **not** submit confidential production logs or PII on free tiers.
