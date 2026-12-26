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

export interface SimilarIncidentMatch {
  source: "resolved_incident" | "past_incident_doc" | string;
  citation_label: string;
  title: string;
  service: string | null;
  environment: string | null;
  status: string | null;
  score: number;
  matched_terms: string[];
  excerpt: string;
  incident_id: string | null;
  document_id: string | null;
  created_at: string | null;
}

export interface SimilarIncidentsResponse {
  incident_id: string;
  project_id: string;
  retrieval_mode: string;
  matches: SimilarIncidentMatch[];
  note: string | null;
}

export function listSimilarIncidents(
  incidentId: string,
  limit = 5,
): Promise<SimilarIncidentsResponse> {
  return apiRequest<SimilarIncidentsResponse>(
    `/api/v1/incidents/${incidentId}/similar?limit=${limit}`,
  );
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

export interface ProposedActionPayload {
  action_type: string;
  target?: string;
  description: string;
}

export interface ApprovalRequestResponse {
  id: string;
  incident_id: string;
  action_type: string;
  action_payload: Record<string, unknown>;
  status: "pending" | "approved" | "rejected" | "expired" | string;
  requested_at: string;
  decided_at: string | null;
  decided_by: string | null;
}

export interface InvestigationLaunchResponse {
  run: WorkflowRunResponse;
  llm_mode: string;
  confidence_label: string;
  confidence_score: number | null;
  citations: string[];
  approval_required: boolean;
  pending_approval_id: string | null;
  approval_decision: string | null;
  approval_execution_note: string | null;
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

export function startInvestigation(
  incidentId: string,
  payload?: { allowlisted_health_url?: string; proposed_action?: ProposedActionPayload },
): Promise<InvestigationLaunchResponse> {
  return apiRequest<InvestigationLaunchResponse>(
    `/api/v1/incidents/${incidentId}/investigations`,
    payload
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(payload),
        }
      : { method: "POST" },
  );
}

export function listApprovals(incidentId: string): Promise<ApprovalRequestResponse[]> {
  return apiRequest<ApprovalRequestResponse[]>(`/api/v1/incidents/${incidentId}/approvals`);
}

export function decideApproval(
  approvalId: string,
  payload: { decision: "approved" | "rejected"; note?: string },
): Promise<ApprovalRequestResponse> {
  return apiRequest<ApprovalRequestResponse>(`/api/v1/approvals/${approvalId}/decision`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export function resumeInvestigation(
  runId: string,
  payload?: { note?: string },
): Promise<InvestigationLaunchResponse> {
  return apiRequest<InvestigationLaunchResponse>(`/api/v1/investigations/${runId}/resume`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload ?? {}),
  });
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

// --- Multi-LLM Catalog & Model Playground ---
export interface LLMProviderStatus {
  provider: string;
  configured: boolean;
  default_model: string;
  connectivity_status: string;
}

export interface LLMModelInfo {
  provider: string;
  model: string;
  display_name: string;
  capabilities: {
    supports_tool_calling: boolean;
    supports_structured_output: boolean;
    supports_streaming: boolean;
    max_context_tokens: number | null;
  };
  free_tier_note: string;
  is_default: boolean;
}

export type PlaygroundMode = "text" | "structured" | "tool_calling";

export interface PlaygroundTarget {
  provider: "gemini" | "groq" | "nvidia";
  model: string;
}

export interface PlaygroundTargetResult {
  provider: string;
  model: string;
  status: "ok" | "error";
  response_text: string | null;
  structured_output: Record<string, unknown> | null;
  tool_calls: Array<Record<string, unknown>> | null;
  latency_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  tool_call_ok: boolean | null;
  structured_output_ok: boolean | null;
  error_type: string | null;
  safe_error_summary: string | null;
}

export interface PlaygroundCompareResponse {
  mode: PlaygroundMode;
  prompt_redacted: boolean;
  results: PlaygroundTargetResult[];
  note: string;
}

export interface SampleIncidentPromptResponse {
  title: string;
  prompt: string;
  simulated: boolean;
}

export function getLLMProviders(): Promise<LLMProviderStatus[]> {
  return apiRequest<LLMProviderStatus[]>("/api/v1/llm/providers");
}

export function getLLMModels(): Promise<LLMModelInfo[]> {
  return apiRequest<LLMModelInfo[]>("/api/v1/llm/models");
}

export function getPlaygroundSampleIncident(): Promise<SampleIncidentPromptResponse> {
  return apiRequest<SampleIncidentPromptResponse>("/api/v1/llm/playground/sample-incident");
}

export function comparePlaygroundModels(payload: {
  project_id?: string;
  prompt: string;
  mode: PlaygroundMode;
  temperature: number;
  targets: PlaygroundTarget[];
}): Promise<PlaygroundCompareResponse> {
  return apiRequest<PlaygroundCompareResponse>("/api/v1/llm/playground/compare", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
}

export interface ProviderProbeResponse {
  provider: string;
  model: string;
  configured: boolean;
  status: "healthy" | "unconfigured" | "auth_error" | "rate_limited" | "error";
  latency_ms: number | null;
  error_type: string | null;
  safe_message: string;
  probed_at: string;
}

export interface FallbackTarget {
  provider: "gemini" | "groq" | "nvidia";
  model: string;
}

export interface AgentAssignmentResponse {
  agent_role: string;
  provider: "gemini" | "groq" | "nvidia" | string;
  model: string;
  temperature: number;
  fallback_chain: FallbackTarget[];
  required_capabilities: string[];
  source: "database" | "env" | "default";
}

export function probeLLMProvider(
  provider: "gemini" | "groq" | "nvidia",
  model?: string,
): Promise<ProviderProbeResponse> {
  return apiRequest<ProviderProbeResponse>(`/api/v1/llm/providers/${provider}/probe`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(model ? { model } : {}),
  });
}

export function listProjectAssignments(projectId: string): Promise<AgentAssignmentResponse[]> {
  return apiRequest<AgentAssignmentResponse[]>(
    `/api/v1/llm/projects/${projectId}/assignments`,
  );
}

export function updateProjectAssignment(
  projectId: string,
  agentRole: string,
  payload: {
    provider: "gemini" | "groq" | "nvidia";
    model: string;
    temperature: number;
    fallback_chain: FallbackTarget[];
    required_capabilities: Record<string, boolean>;
  },
): Promise<AgentAssignmentResponse> {
  return apiRequest<AgentAssignmentResponse>(
    `/api/v1/llm/projects/${projectId}/assignments/${encodeURIComponent(agentRole)}`,
    {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}

export interface LLMCallTraceResponse {
  id: string;
  project_id: string | null;
  incident_id: string | null;
  workflow_run_id: string | null;
  source: "agent" | "playground" | "eval" | string;
  agent_role: string | null;
  provider: string;
  model: string;
  attempt: number;
  fallback_from: string | null;
  error_type: string | null;
  latency_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  tool_call_ok: boolean | null;
  structured_output_ok: boolean | null;
  safe_error_summary: string | null;
  created_at: string;
}

export interface BenchmarkSuiteResponse {
  suite_version: string;
  description: string;
  simulated: boolean;
  case_count: number;
  cases: Array<{
    incident_key: string;
    title: string;
    service: string;
    environment: string;
    expected_category: string;
  }>;
}

export interface EvaluationResultResponse {
  id: string;
  run_id: string;
  incident_key: string;
  provider: string;
  model: string;
  classification_score: number | null;
  log_quality_score: number | null;
  reasoning_score: number | null;
  grounding_score: number | null;
  citation_score: number | null;
  tool_call_ok: boolean | null;
  structured_output_ok: boolean | null;
  latency_ms: number | null;
  input_tokens: number | null;
  output_tokens: number | null;
  raw_output_json: Record<string, unknown> | null;
  created_at: string;
}

export interface EvaluationRunResponse {
  id: string;
  project_id: string | null;
  suite_version: string;
  status: string;
  started_at: string;
  completed_at: string | null;
  summary_json: {
    suite_version?: string;
    case_count?: number;
    note?: string;
    models?: Record<string, Record<string, number | null>>;
  };
}

export interface EvaluationRunDetailResponse extends EvaluationRunResponse {
  results: EvaluationResultResponse[];
}

export function listProjectTraces(
  projectId: string,
  params?: { source?: string; provider?: string; limit?: number },
): Promise<LLMCallTraceResponse[]> {
  const qs = new URLSearchParams();
  if (params?.source) qs.set("source", params.source);
  if (params?.provider) qs.set("provider", params.provider);
  if (params?.limit) qs.set("limit", String(params.limit));
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  return apiRequest<LLMCallTraceResponse[]>(
    `/api/v1/llm/projects/${projectId}/traces${suffix}`,
  );
}

export function getBenchmarkSuite(): Promise<BenchmarkSuiteResponse> {
  return apiRequest<BenchmarkSuiteResponse>("/api/v1/llm/evaluations/suite");
}

export function listProjectEvaluations(projectId: string): Promise<EvaluationRunResponse[]> {
  return apiRequest<EvaluationRunResponse[]>(
    `/api/v1/llm/projects/${projectId}/evaluations`,
  );
}

export function getProjectEvaluationDetail(
  projectId: string,
  runId: string,
): Promise<EvaluationRunDetailResponse> {
  return apiRequest<EvaluationRunDetailResponse>(
    `/api/v1/llm/projects/${projectId}/evaluations/${runId}`,
  );
}

export function runProjectEvaluation(
  projectId: string,
  payload: { targets: PlaygroundTarget[]; temperature?: number },
): Promise<EvaluationRunDetailResponse> {
  return apiRequest<EvaluationRunDetailResponse>(
    `/api/v1/llm/projects/${projectId}/evaluations`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
}
