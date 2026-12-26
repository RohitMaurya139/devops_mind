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

export interface AuthModeResponse {
  local_dev_auth_mode: boolean;
  environment: string;
}

export interface UserResponse {
  id: string;
  email: string;
  full_name: string | null;
  is_local_dev: boolean;
  is_active: boolean;
  created_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserResponse;
}

export interface ProjectResponse {
  id: string;
  owner_id: string;
  name: string;
  description: string | null;
  created_at: string;
  updated_at: string;
}

export type IncidentSeverity = "low" | "medium" | "high" | "critical";
export type IncidentStatus =
  | "open"
  | "investigating"
  | "approval_required"
  | "needs_user_input"
  | "resolved"
  | "closed"
  | "failed"
  | "cancelled";

export interface IncidentResponse {
  id: string;
  project_id: string;
  created_by: string;
  title: string;
  description: string;
  service: string;
  environment: string;
  severity: IncidentSeverity;
  status: IncidentStatus;
  created_at: string;
  updated_at: string;
}

export interface IncidentListResponse {
  items: IncidentResponse[];
  total: number;
  limit: number;
  offset: number;
}

export interface IncidentEventResponse {
  id: string;
  incident_id: string;
  event_type: string;
  message: string;
  payload_json: Record<string, unknown>;
  created_at: string;
}

export interface LogFileResponse {
  id: string;
  incident_id: string;
  filename: string;
  content_type: string;
  size_bytes: number;
  parsed_status: string;
  created_at: string;
}

export interface LogFilePreviewResponse extends LogFileResponse {
  preview: string;
  truncated: boolean;
  secrets_redacted: boolean;
}

export interface ErrorSignature {
  signature: string;
  error_class: string | null;
  count: number;
  first_seen: string | null;
  last_seen: string | null;
  sample_line: string;
}

export interface ParsedLogSummary {
  total_lines: number;
  non_empty_lines: number;
  timestamped_lines: number;
  first_timestamp: string | null;
  last_timestamp: string | null;
  severity_counts: Record<string, number>;
  services: string[];
  http_status_counts: Record<string, number>;
  error_signatures: ErrorSignature[];
  stack_traces: Array<{ header: string; timestamp: string | null; frames: string[] }>;
  notable_events: string[];
  truncated: boolean;
}

export interface ParsedLogResponse {
  log_file_id: string;
  parsed_status: string;
  summary: ParsedLogSummary;
  evidence_items_created: number;
}

export interface EvidenceItemResponse {
  id: string;
  incident_id: string;
  source_type: string;
  source_reference: string;
  excerpt: string;
  observed_at: string | null;
  metadata_json: Record<string, unknown>;
  created_at: string;
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

const TOKEN_STORAGE_KEY = "devopsmind_access_token";

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_BASE_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  return "http://localhost:8000";
}

export function getStoredToken(): string | null {
  if (typeof window === "undefined") {
    return null;
  }
  return window.localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token: string): void {
  if (typeof window !== "undefined") {
    window.localStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
}

export function clearStoredToken(): void {
  if (typeof window !== "undefined") {
    window.localStorage.removeItem(TOKEN_STORAGE_KEY);
  }
}

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (!headers.has("Accept")) {
    headers.set("Accept", "application/json");
  }
  const activeToken = token === undefined ? getStoredToken() : token;
  if (activeToken) {
    headers.set("Authorization", `Bearer ${activeToken}`);
  }
  const response = await fetch(`${getApiBaseUrl()}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (!response.ok) {
    let detail = `Request failed (HTTP ${response.status})`;
    try {
      const errBody = (await response.json()) as { detail?: unknown };
      if (typeof errBody.detail === "string") {
        detail = errBody.detail;
      } else if (Array.isArray(errBody.detail) && errBody.detail.length > 0) {
        const first = errBody.detail[0] as { msg?: string };
        if (first?.msg) {
          detail = first.msg;
        }
      }
    } catch {
      // Keep default HTTP status message.
    }
    throw new ApiError(detail, response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function fetchBackendHealth(): Promise<{
  ok: boolean;
  data?: HealthResponse;
  error?: string;
}> {
  try {
    const data = await apiRequest<HealthResponse>("/api/v1/health", { method: "GET" }, null);
    return { ok: true, data };
  } catch (err) {
    const message = err instanceof Error ? err.message : "Unable to reach backend";
    return { ok: false, error: message };
  }
}

// --- Auth ---
export function getAuthMode(): Promise<AuthModeResponse> {
  return apiRequest<AuthModeResponse>("/api/v1/auth/mode", { method: "GET" }, null);
}

export function registerUser(payload: {
  email: string;
  password: string;
  full_name?: string;
}): Promise<TokenResponse> {
  return apiRequest<TokenResponse>(
    "/api/v1/auth/register",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    null,
  );
}

export function loginUser(payload: { email: string; password: string }): Promise<TokenResponse> {
  return apiRequest<TokenResponse>(
    "/api/v1/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
    null,
  );
}

export function loginLocalDev(): Promise<TokenResponse> {
  return apiRequest<TokenResponse>("/api/v1/auth/local-dev", { method: "POST" }, null);
}

export function fetchCurrentUser(token?: string | null): Promise<UserResponse> {
  return apiRequest<UserResponse>("/api/v1/auth/me", { method: "GET" }, token);
}

// --- Projects ---
export function listProjects(): Promise<ProjectResponse[]> {
  return apiRequest<ProjectResponse[]>("/api/v1/projects");
}

export function createProject(payload: {
  name: string;
  description?: string;
}): Promise<ProjectResponse> {
  return apiRequest<ProjectResponse>("/api/v1/projects", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

// --- Incidents ---
export function listIncidents(params?: {
  project_id?: string;
  status?: string;
  severity?: string;
  service?: string;
  limit?: number;
  offset?: number;
}): Promise<IncidentListResponse> {
  const query = new URLSearchParams();
  if (params?.project_id) query.set("project_id", params.project_id);
  if (params?.status) query.set("status", params.status);
  if (params?.severity) query.set("severity", params.severity);
  if (params?.service) query.set("service", params.service);
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  if (params?.offset !== undefined) query.set("offset", String(params.offset));
  const suffix = query.toString() ? `?${query.toString()}` : "";
  return apiRequest<IncidentListResponse>(`/api/v1/incidents${suffix}`);
}

export function getIncident(incidentId: string): Promise<IncidentResponse> {
  return apiRequest<IncidentResponse>(`/api/v1/incidents/${incidentId}`);
}

export function createIncident(payload: {
  project_id: string;
  title: string;
  description: string;
  service: string;
  environment: string;
  severity: IncidentSeverity;
}): Promise<IncidentResponse> {
  return apiRequest<IncidentResponse>("/api/v1/incidents", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function updateIncident(
  incidentId: string,
  payload: Partial<{
    title: string;
    description: string;
    service: string;
    environment: string;
    severity: IncidentSeverity;
    status: IncidentStatus;
  }>,
): Promise<IncidentResponse> {
  return apiRequest<IncidentResponse>(`/api/v1/incidents/${incidentId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteIncident(incidentId: string): Promise<void> {
  return apiRequest<void>(`/api/v1/incidents/${incidentId}`, { method: "DELETE" });
}

export function listIncidentEvents(incidentId: string): Promise<IncidentEventResponse[]> {
  return apiRequest<IncidentEventResponse[]>(`/api/v1/incidents/${incidentId}/events`);
}

export function listIncidentEvidence(incidentId: string): Promise<EvidenceItemResponse[]> {
  return apiRequest<EvidenceItemResponse[]>(`/api/v1/incidents/${incidentId}/evidence`);
}

// --- Logs ---
export function listLogs(incidentId: string): Promise<LogFileResponse[]> {
  return apiRequest<LogFileResponse[]>(`/api/v1/incidents/${incidentId}/logs`);
}

export function uploadLogFile(incidentId: string, file: File): Promise<LogFileResponse> {
  const formData = new FormData();
  formData.append("file", file);
  return apiRequest<LogFileResponse>(`/api/v1/incidents/${incidentId}/logs`, {
    method: "POST",
    body: formData,
  });
}

export function pasteLogText(
  incidentId: string,
  payload: { filename: string; content: string },
): Promise<LogFileResponse> {
  return apiRequest<LogFileResponse>(`/api/v1/incidents/${incidentId}/logs/paste`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function getLogPreview(
  incidentId: string,
  logId: string,
): Promise<LogFilePreviewResponse> {
  return apiRequest<LogFilePreviewResponse>(`/api/v1/incidents/${incidentId}/logs/${logId}`);
}

export function parseLogFile(incidentId: string, logId: string): Promise<ParsedLogResponse> {
  return apiRequest<ParsedLogResponse>(`/api/v1/incidents/${incidentId}/logs/${logId}/parse`, {
    method: "POST",
  });
}

export function deleteLogFile(incidentId: string, logId: string): Promise<void> {
  return apiRequest<void>(`/api/v1/incidents/${incidentId}/logs/${logId}`, { method: "DELETE" });
}

// --- Knowledge Base & Hybrid RAG ---
export type DocumentSourceType = "runbook" | "deployment_diff" | "past_incident" | "log" | "doc";

export interface KnowledgeDocumentResponse {
  id: string;
  project_id: string;
  filename: string;
  source_type: DocumentSourceType;
  metadata_json: Record<string, unknown>;
  chunk_count: number;
  created_at: string;
  updated_at: string;
}

export interface KnowledgeIngestResponse extends KnowledgeDocumentResponse {
  chunks_created: number;
  embedded: boolean;
  index_version: number | null;
  embedding_note: string | null;
}

export interface ReindexResponse {
  project_id: string;
  index_version: number;
  status: string;
  provider: string;
  model: string;
  dimensions: number;
  documents_reindexed: number;
  chunks_reindexed: number;
}

export interface RetrievedChunkResponse {
  chunk_id: string;
  document_id: string;
  filename: string;
  source_type: string;
  chunk_index: number;
  section: string | null;
  excerpt: string;
  score: number;
  retrieval_mode: string;
  citation_label: string;
  metadata_json: Record<string, unknown>;
}

export interface KnowledgeSearchResponse {
  query: string;
  retrieval_mode: string;
  found_relevant: boolean;
  note: string | null;
  results: RetrievedChunkResponse[];
}

export function listKnowledgeDocuments(projectId?: string): Promise<KnowledgeDocumentResponse[]> {
  const suffix = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
  return apiRequest<KnowledgeDocumentResponse[]>(`/api/v1/knowledge/documents${suffix}`);
}

export function uploadKnowledgeDocument(payload: {
  project_id: string;
  source_type: DocumentSourceType;
  service?: string;
  file: File;
}): Promise<KnowledgeIngestResponse> {
  const formData = new FormData();
  formData.append("project_id", payload.project_id);
  formData.append("source_type", payload.source_type);
  if (payload.service?.trim()) {
    formData.append("service", payload.service.trim());
  }
  formData.append("file", payload.file);
  return apiRequest<KnowledgeIngestResponse>("/api/v1/knowledge/documents", {
    method: "POST",
    body: formData,
  });
}

export function pasteKnowledgeDocument(payload: {
  project_id: string;
  filename: string;
  source_type: DocumentSourceType;
  service?: string;
  content: string;
}): Promise<KnowledgeIngestResponse> {
  return apiRequest<KnowledgeIngestResponse>("/api/v1/knowledge/documents/paste", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteKnowledgeDocument(documentId: string): Promise<void> {
  return apiRequest<void>(`/api/v1/knowledge/documents/${documentId}`, { method: "DELETE" });
}

export function reindexKnowledgeProject(projectId: string): Promise<ReindexResponse> {
  return apiRequest<ReindexResponse>(`/api/v1/knowledge/projects/${projectId}/reindex`, {
    method: "POST",
  });
}

export function searchKnowledgeBase(payload: {
  project_id: string;
  query: string;
  top_k?: number;
  source_type?: DocumentSourceType;
  service?: string;
}): Promise<KnowledgeSearchResponse> {
  return apiRequest<KnowledgeSearchResponse>("/api/v1/knowledge/search", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

// --- Integrations ---
export interface IntegrationResponse {
  id: string;
  project_id: string;
  provider: string;
  display_name: string;
  has_secret_reference: boolean;
  configuration_json: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface AllowlistStatusResponse {
  allowed_hosts: string[];
  external_health_checks_enabled: boolean;
  note: string;
}

export function getHealthAllowlist(): Promise<AllowlistStatusResponse> {
  return apiRequest<AllowlistStatusResponse>("/api/v1/integrations/allowlist");
}

export function listIntegrations(projectId?: string): Promise<IntegrationResponse[]> {
  const suffix = projectId ? `?project_id=${encodeURIComponent(projectId)}` : "";
  return apiRequest<IntegrationResponse[]>(`/api/v1/integrations${suffix}`);
}

export function connectGitHubIntegration(payload: {
  project_id: string;
  display_name: string;
  repository: string;
  token_env_var?: string;
}): Promise<IntegrationResponse> {
  return apiRequest<IntegrationResponse>("/api/v1/integrations/github/connect", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function deleteIntegration(integrationId: string): Promise<void> {
  return apiRequest<void>(`/api/v1/integrations/${integrationId}`, { method: "DELETE" });
}

// --- Investigations, Findings & Reports ---
export interface WorkflowRunResponse {
  id: string;
  incident_id: string;
  graph_thread_id: string;
  status: string;
  started_at: string;
  completed_at: string | null;
  error_summary: string | null;
}

export interface InvestigationLaunchResponse {
  run: WorkflowRunResponse;
  llm_mode: string;
  confidence_label: string;
  confidence_score: number | null;
  citations: string[];
  approval_required: boolean;
  errors: string[];
  report_markdown: string;
}

export interface FindingResponse {
  id: string;
  incident_id: string;
  title: string;
  description: string;
  finding_type: string;
  confidence: number | null;
  status: string;
  created_at: string;
}

export interface ReportResponse {
  id: string;
  incident_id: string;
  report_markdown: string;
  created_at: string;
}

export function startInvestigation(incidentId: string): Promise<InvestigationLaunchResponse> {
  return apiRequest<InvestigationLaunchResponse>(
    `/api/v1/incidents/${incidentId}/investigations`,
    { method: "POST" },
  );
}

export function listInvestigations(incidentId: string): Promise<WorkflowRunResponse[]> {
  return apiRequest<WorkflowRunResponse[]>(`/api/v1/incidents/${incidentId}/investigations`);
}

export function listFindings(incidentId: string): Promise<FindingResponse[]> {
  return apiRequest<FindingResponse[]>(`/api/v1/incidents/${incidentId}/findings`);
}

export async function getLatestReport(incidentId: string): Promise<ReportResponse | null> {
  try {
    return await apiRequest<ReportResponse>(`/api/v1/incidents/${incidentId}/report`);
  } catch (err) {
    if (err instanceof ApiError && err.status === 404) {
      return null;
    }
    throw err;
  }
}
