export interface ProviderConfigSummary {
  configured: boolean;
  connectivity_status: string;
}

export interface HealthResponse {
  status: string;
  app_name: string;
  version: string;
  environment: string;
  timestamp: string;
  database_status: string;
  default_llm_provider: string;
  llm_providers: Record<string, ProviderConfigSummary>;
  embeddings: {
    provider: string;
    model: string;
    dimensions: number;
  };
  notes: string[];
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  return "http://localhost:8000";
}

export async function fetchBackendHealth(): Promise<{
  ok: boolean;
  data?: HealthResponse;
  error?: string;
}> {
  const url = `${getApiBaseUrl()}/api/v1/health`;
  try {
    const response = await fetch(url, {
      method: "GET",
      headers: { Accept: "application/json" },
      cache: "no-store",
    });
    if (!response.ok) {
      return { ok: false, error: `Backend returned HTTP ${response.status}` };
    }
    const data = (await response.json()) as HealthResponse;
    return { ok: true, data };
  } catch (err) {
    const message = err instanceof Error ? err.message : "Unable to reach backend";
    return { ok: false, error: message };
  }
}
