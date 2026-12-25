import { PhasePlaceholder } from "@/components/PhasePlaceholder";

export default function SettingsPage() {
  return (
    <PhasePlaceholder
      title="Settings & LLM Provider Configuration"
      phase="Phase 3 & 8"
      description="Manage Gemini, Groq, and NVIDIA NIM selections, per-agent model assignments, fallback ordering, masked key presence flags, and explicit live connectivity tests."
    />
  );
}
