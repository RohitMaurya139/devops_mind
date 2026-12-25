import { PhasePlaceholder } from "@/components/PhasePlaceholder";

export default function IntegrationsPage() {
  return (
    <PhasePlaceholder
      title="Integrations"
      phase="Phase 5"
      description="Configure read-only GitHub repository access (tokens stored safely backend-side) and explicit SSRF-protected health check allowlists."
    />
  );
}
