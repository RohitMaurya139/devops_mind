"""Separate embedding provider abstraction (implemented in Phase 4).

Default target: free-tier hosted embeddings (`GoogleGenerativeAIEmbeddings` with
`output_dimensionality=768`, or `NVIDIAEmbeddings`). Optional lightweight local
embeddings may be enabled explicitly via configuration.
"""
