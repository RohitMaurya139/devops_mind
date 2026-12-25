import { PhasePlaceholder } from "@/components/PhasePlaceholder";

export default function ModelPlaygroundPage() {
  return (
    <PhasePlaceholder
      title="Model Playground"
      phase="Phase 8"
      description="Compare Google Gemini, Groq, and NVIDIA NIM side by side on prompts and sample DevOps incidents (latency, token usage when reported, tool-calling success, structured-output validity, and errors). Protected with rate limits and strict input validation."
    />
  );
}
