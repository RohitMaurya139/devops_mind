-- Enable pgvector for semantic embeddings (Hybrid RAG)
CREATE EXTENSION IF NOT EXISTS vector;

-- Enable pg_trgm for fuzzy error code / stack-trace keyword matching
CREATE EXTENSION IF NOT EXISTS pg_trgm;
