import { PhasePlaceholder } from "@/components/PhasePlaceholder";

export default function KnowledgeBasePage() {
  return (
    <PhasePlaceholder
      title="Knowledge Base"
      phase="Phase 4"
      description="Upload runbooks and past incident reports into PostgreSQL + pgvector using free-tier hosted embeddings (768-dim Gemini or NVIDIA) with hybrid semantic + keyword search and source citations."
    />
  );
}
