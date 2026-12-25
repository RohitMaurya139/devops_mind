# Evaluation Datasets & Reports (`evals/`)

This directory will store the fixed, versioned DevOpsMind evaluation dataset and generated comparison reports for:

- **Retrieval quality** (`Recall@k` / hit rate across runbooks and prior incidents)
- **Multi-LLM model benchmarks** (`backend/app/llm/model_evaluator.py`) comparing Google Gemini, Groq, and NVIDIA NIM across classification accuracy, log analysis quality, root-cause reasoning, evidence grounding, citation correctness, tool-calling success, structured-output validity, latency, and token usage (when reported by the provider).

Evaluation scripts and datasets are implemented in Phase 4 (RAG retrieval eval) and Phase 8 (full multi-LLM benchmark suite).
