"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import {
  AlertCircle,
  ArrowLeft,
  CheckCircle2,
  Download,
  Eye,
  FileText,
  Play,
  ShieldAlert,
  Sparkles,
  Trash2,
  Upload,
  XCircle,
} from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import {
  decideApproval,
  deleteIncident,
  deleteLogFile,
  getIncident,
  getLatestReport,
  getLogPreview,
  listApprovals,
  listFindings,
  listIncidentEvents,
  listIncidentEvidence,
  listInvestigations,
  listLogs,
  listSimilarIncidents,
  parseLogFile,
  pasteLogText,
  resumeInvestigation,
  startInvestigation,
  updateIncident,
  uploadLogFile,
  type ApprovalRequestResponse,
  type EvidenceItemResponse,
  type FindingResponse,
  type IncidentEventResponse,
  type IncidentResponse,
  type IncidentStatus,
  type InvestigationLaunchResponse,
  type LogFilePreviewResponse,
  type LogFileResponse,
  type ParsedLogSummary,
  type ReportResponse,
  type SimilarIncidentsResponse,
  type WorkflowRunResponse,
} from "@/lib/api/client";

const STATUS_OPTIONS: IncidentStatus[] = [
  "open",
  "investigating",
  "approval_required",
  "needs_user_input",
  "resolved",
  "closed",
  "failed",
  "cancelled",
];

function IncidentDetailContent() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const incidentId = params.id;

  const [incident, setIncident] = useState<IncidentResponse | null>(null);
  const [logs, setLogs] = useState<LogFileResponse[]>([]);
  const [evidence, setEvidence] = useState<EvidenceItemResponse[]>([]);
  const [events, setEvents] = useState<IncidentEventResponse[]>([]);
  const [runs, setRuns] = useState<WorkflowRunResponse[]>([]);
  const [approvals, setApprovals] = useState<ApprovalRequestResponse[]>([]);
  const [approvalNotes, setApprovalNotes] = useState<Record<string, string>>({});
  const [findings, setFindings] = useState<FindingResponse[]>([]);
  const [similar, setSimilar] = useState<SimilarIncidentsResponse | null>(null);
  const [report, setReport] = useState<ReportResponse | null>(null);
  const [lastLaunch, setLastLaunch] = useState<InvestigationLaunchResponse | null>(null);
  const [preview, setPreview] = useState<LogFilePreviewResponse | null>(null);
  const [lastParsed, setLastParsed] = useState<ParsedLogSummary | null>(null);
  const [pasteText, setPasteText] = useState("");
  const [pasteFilename, setPasteFilename] = useState("pasted.log");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [inc, logRows, evRows, eventRows, runRows, approvalRows, findingRows, similarRes, rep] =
        await Promise.all([
          getIncident(incidentId),
          listLogs(incidentId),
          listIncidentEvidence(incidentId),
          listIncidentEvents(incidentId),
          listInvestigations(incidentId),
          listApprovals(incidentId),
          listFindings(incidentId),
          listSimilarIncidents(incidentId, 5),
          getLatestReport(incidentId),
        ]);
      setIncident(inc);
      setLogs(logRows);
      setEvidence(evRows);
      setEvents(eventRows);
      setRuns(runRows);
      setApprovals(approvalRows);
      setFindings(findingRows);
      setSimilar(similarRes);
      setReport(rep);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incident.");
    } finally {
      setLoading(false);
    }
  }, [incidentId]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleRunInvestigation() {
    setBusy(true);
    setError(null);
    try {
      const launch = await startInvestigation(incidentId);
      setLastLaunch(launch);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Investigation failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleApprovalDecision(
    approvalId: string,
    decision: "approved" | "rejected",
  ) {
    setBusy(true);
    setError(null);
    try {
      const note = approvalNotes[approvalId]?.trim() || undefined;
      await decideApproval(approvalId, { decision, note });
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not record approval decision.");
    } finally {
      setBusy(false);
    }
  }

  async function handleResumeRun(runId: string, note?: string) {
    setBusy(true);
    setError(null);
    try {
      const launch = await resumeInvestigation(runId, { note: note?.trim() || undefined });
      setLastLaunch(launch);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not resume investigation.");
    } finally {
      setBusy(false);
    }
  }

  function handleDownloadReport() {
    if (!report || !incident) return;
    const blob = new Blob([report.report_markdown], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `incident-${incident.service}-report.md`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function handleStatusChange(nextStatus: IncidentStatus) {
    if (!incident) return;
    setBusy(true);
    setError(null);
    try {
      const updated = await updateIncident(incident.id, { status: nextStatus });
      setIncident(updated);
      setEvents(await listIncidentEvents(incident.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update status.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDeleteIncident() {
    if (!incident || !window.confirm("Delete this incident and its logs/evidence?")) return;
    setBusy(true);
    try {
      await deleteIncident(incident.id);
      router.push("/incidents");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to delete incident.");
      setBusy(false);
    }
  }

  async function handleUpload(file: File | undefined) {
    if (!file) return;
    setBusy(true);
    setError(null);
    try {
      await uploadLogFile(incidentId, file);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePaste() {
    if (!pasteText.trim()) return;
    setBusy(true);
    setError(null);
    try {
      await pasteLogText(incidentId, {
        filename: pasteFilename.trim() || "pasted.log",
        content: pasteText,
      });
      setPasteText("");
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Paste upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleParse(logId: string) {
    setBusy(true);
    setError(null);
    try {
      const res = await parseLogFile(incidentId, logId);
      setLastParsed(res.summary);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Parsing failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePreview(logId: string) {
    setError(null);
    try {
      setPreview(await getLogPreview(incidentId, logId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Preview unavailable.");
    }
  }

  async function handleDeleteLog(logId: string) {
    setBusy(true);
    setError(null);
    try {
      await deleteLogFile(incidentId, logId);
      if (preview?.id === logId) setPreview(null);
      await loadAll();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not delete log.");
    } finally {
      setBusy(false);
    }
  }

  if (loading && !incident) {
    return (
      <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-8 text-sm text-slate-400">
        Loading incident...
      </div>
    );
  }

  if (!incident) {
    return (
      <div className="space-y-4">
        <Link href="/incidents" className="inline-flex items-center gap-1.5 text-xs text-cyan-400">
          <ArrowLeft className="h-3.5 w-3.5" /> Back to Incidents
        </Link>
        <div className="rounded-xl border border-red-500/30 bg-red-500/10 p-6 text-sm text-red-200">
          {error ?? "Incident not found."}
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <Link
        href="/incidents"
        className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-cyan-300"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Incidents
      </Link>

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="max-w-3xl">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-xl font-semibold text-white">{incident.title}</h1>
              {incident.title.includes("[DEMO]") && (
                <span className="rounded border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[10px] font-medium text-amber-300">
                  Simulated Demo
                </span>
              )}
            </div>
            <p className="mt-2 whitespace-pre-wrap text-sm text-slate-300">
              {incident.description}
            </p>
            <div className="mt-3 flex flex-wrap gap-3 text-xs text-slate-400">
              <span>
                Service: <strong className="text-slate-200">{incident.service}</strong>
              </span>
              <span>
                Environment: <strong className="text-slate-200">{incident.environment}</strong>
              </span>
              <span>
                Severity:{" "}
                <strong className="capitalize text-slate-200">{incident.severity}</strong>
              </span>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleRunInvestigation()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-1.5 text-xs font-medium text-slate-950 transition hover:bg-cyan-400 disabled:opacity-60"
            >
              <Sparkles className="h-3.5 w-3.5" />
              {busy ? "Running..." : "Run Investigation"}
            </button>
            <select
              aria-label="Incident status"
              disabled={busy}
              value={incident.status}
              onChange={(e) => void handleStatusChange(e.target.value as IncidentStatus)}
              className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-1.5 text-xs capitalize text-slate-200 focus:border-cyan-500 focus:outline-none"
            >
              {STATUS_OPTIONS.map((opt) => (
                <option key={opt} value={opt}>
                  {opt.replaceAll("_", " ")}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={busy}
              onClick={() => void handleDeleteIncident()}
              className="inline-flex items-center gap-1 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-1.5 text-xs font-medium text-red-200 hover:bg-red-500/20"
            >
              <Trash2 className="h-3.5 w-3.5" /> Delete
            </button>
          </div>
        </div>

        {lastLaunch && (
          <div className="mt-4 rounded-lg border border-cyan-500/30 bg-cyan-500/5 p-3 text-xs text-slate-200">
            <div className="flex flex-wrap items-center gap-3">
              <span>
                Status:{" "}
                <strong className="capitalize text-cyan-300">
                  {lastLaunch.run.status.replaceAll("_", " ")}
                </strong>
              </span>
              <span>
                Assessment:{" "}
                <strong className="capitalize text-white">{lastLaunch.confidence_label}</strong>
              </span>
              <span>
                LLM Mode: <strong className="text-slate-300">{lastLaunch.llm_mode}</strong>
              </span>
              <span>
                Citations: <strong className="text-slate-300">{lastLaunch.citations.length}</strong>
              </span>
            </div>
            {lastLaunch.approval_required && (
              <p className="mt-1.5 text-amber-300">
                Human approval is required before executing any write or change action.
              </p>
            )}
          </div>
        )}
      </section>

      {approvals.length > 0 && (
        <section className="rounded-xl border border-amber-500/30 bg-[#0f1622] p-6">
          <div className="flex items-center gap-2">
            <ShieldAlert className="h-4 w-4 text-amber-300" />
            <h2 className="text-sm font-semibold text-white">
              Human Approvals ({approvals.length})
            </h2>
          </div>
          <p className="mt-1 text-xs text-slate-400">
            Write or change operations pause via LangGraph interrupt until explicitly approved or
            rejected. No automatic write runs without approval.
          </p>
          <ul className="mt-4 space-y-3">
            {approvals.map((req) => {
              const payloadRunId =
                typeof req.action_payload.workflow_run_id === "string"
                  ? req.action_payload.workflow_run_id
                  : null;
              const pausedRun = payloadRunId
                ? runs.find((r) => r.id === payloadRunId && r.status === "approval_required")
                : undefined;
              const isPending = req.status === "pending";
              return (
                <li
                  key={req.id}
                  className="rounded-lg border border-slate-800 bg-[#0b1019] p-4 text-xs"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <span className="font-semibold text-amber-200">{req.action_type}</span>
                    <span
                      className={`rounded border px-2 py-0.5 text-[10px] font-medium uppercase ${
                        req.status === "approved"
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                          : req.status === "rejected"
                            ? "border-red-500/40 bg-red-500/10 text-red-300"
                            : "border-amber-500/40 bg-amber-500/10 text-amber-300"
                      }`}
                    >
                      {req.status}
                    </span>
                  </div>
                  <pre className="mt-2 max-h-40 overflow-auto whitespace-pre-wrap rounded border border-slate-800 bg-[#090d14] p-2.5 font-mono text-[11px] text-slate-300">
                    {JSON.stringify(req.action_payload, null, 2)}
                  </pre>

                  {isPending && (
                    <div className="mt-3 flex flex-wrap items-center gap-2">
                      <input
                        type="text"
                        value={approvalNotes[req.id] ?? ""}
                        onChange={(e) =>
                          setApprovalNotes((prev) => ({ ...prev, [req.id]: e.target.value }))
                        }
                        placeholder="Optional reviewer note (audited)..."
                        aria-label={`Reviewer note for ${req.action_type}`}
                        className="min-w-56 flex-1 rounded-lg border border-slate-700 bg-[#090d14] px-2.5 py-1.5 text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                      />
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleApprovalDecision(req.id, "approved")}
                        className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-3 py-1.5 text-xs font-medium text-emerald-200 hover:bg-emerald-500/25 disabled:opacity-50"
                      >
                        <CheckCircle2 className="h-3.5 w-3.5" /> Approve
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleApprovalDecision(req.id, "rejected")}
                        className="inline-flex items-center gap-1 rounded-lg border border-red-500/40 bg-red-500/15 px-3 py-1.5 text-xs font-medium text-red-200 hover:bg-red-500/25 disabled:opacity-50"
                      >
                        <XCircle className="h-3.5 w-3.5" /> Reject
                      </button>
                    </div>
                  )}

                  {!isPending && pausedRun && (
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-3">
                      <span className="text-[11px] text-slate-400">
                        Decision recorded. Resume paused workflow run{" "}
                        <span className="font-mono text-slate-200">
                          {pausedRun.graph_thread_id}
                        </span>
                        .
                      </span>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => void handleResumeRun(pausedRun.id, approvalNotes[req.id])}
                        className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                      >
                        <Play className="h-3.5 w-3.5" /> Resume Investigation
                      </button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}

      {(report || findings.length > 0 || runs.length > 0) && (
        <section className="grid gap-6 lg:grid-cols-2">
          <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
            <h2 className="text-sm font-semibold text-white">
              Hypotheses &amp; Findings ({findings.length})
            </h2>
            {findings.length === 0 ? (
              <p className="mt-3 text-xs text-slate-500">No findings persisted yet.</p>
            ) : (
              <ul className="mt-4 space-y-3">
                {findings.map((f) => (
                  <li
                    key={f.id}
                    className="rounded-lg border border-slate-800 bg-[#0b1019] p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-cyan-300">{f.title}</span>
                      <span className="text-[11px] text-slate-400">
                        {f.confidence !== null ? `${Math.round(f.confidence * 100)}%` : "N/A"}
                      </span>
                    </div>
                    <p className="mt-1.5 whitespace-pre-wrap text-slate-300">{f.description}</p>
                  </li>
                ))}
              </ul>
            )}

            {runs.length > 0 && (
              <div className="mt-5 border-t border-slate-800 pt-4">
                <p className="text-xs font-medium text-slate-400">Recent Runs ({runs.length})</p>
                <ul className="mt-2 space-y-1.5 text-xs">
                  {runs.slice(0, 4).map((r) => (
                    <li key={r.id} className="flex items-center justify-between text-slate-400">
                      <span className="font-mono text-[11px]">{r.graph_thread_id}</span>
                      <span className="capitalize text-slate-200">
                        {r.status.replaceAll("_", " ")}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-sm font-semibold text-white">Investigation Report</h2>
              {report && (
                <button
                  type="button"
                  onClick={handleDownloadReport}
                  className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                >
                  <Download className="h-3.5 w-3.5" /> Download .md
                </button>
              )}
            </div>
            {report ? (
              <pre className="mt-3 max-h-96 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-[#090d14] p-4 font-mono text-xs text-slate-300">
                {report.report_markdown}
              </pre>
            ) : (
              <p className="mt-3 text-xs text-slate-500">
                Click &quot;Run Investigation&quot; to generate a grounded Markdown report.
              </p>
            )}
          </div>
        </section>
      )}

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-white">Logs ({logs.length})</h2>
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20">
            <Upload className="h-3.5 w-3.5" />
            Upload .log / .txt
            <input
              type="file"
              accept=".log,.txt,text/plain"
              className="hidden"
              disabled={busy}
              onChange={(e) => void handleUpload(e.target.files?.[0])}
            />
          </label>
        </div>

        <div className="mt-4 rounded-lg border border-slate-800 bg-[#0b1019] p-4">
          <div className="flex flex-wrap items-center gap-2">
            <input
              type="text"
              value={pasteFilename}
              onChange={(e) => setPasteFilename(e.target.value)}
              placeholder="pasted.log"
              aria-label="Log filename"
              className="w-44 rounded-lg border border-slate-700 bg-[#090d14] px-2.5 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
            />
            <button
              type="button"
              disabled={busy || !pasteText.trim()}
              onClick={() => void handlePaste()}
              className="rounded-lg bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
            >
              Save Pasted Log
            </button>
          </div>
          <textarea
            rows={3}
            value={pasteText}
            onChange={(e) => setPasteText(e.target.value)}
            placeholder="Paste application log lines here (secrets are redacted automatically)..."
            className="mt-2 w-full rounded-lg border border-slate-700 bg-[#090d14] p-2.5 font-mono text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        {logs.length === 0 ? (
          <p className="mt-4 text-xs text-slate-500">No logs attached yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-800">
            {logs.map((log) => (
              <li key={log.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="flex items-center gap-2.5">
                  <FileText className="h-4 w-4 text-slate-400" />
                  <div>
                    <p className="text-sm font-medium text-slate-100">{log.filename}</p>
                    <p className="text-xs text-slate-500">
                      {log.size_bytes} bytes · status:{" "}
                      <span className="capitalize text-slate-300">{log.parsed_status}</span>
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handlePreview(log.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                  >
                    <Eye className="h-3.5 w-3.5" /> Preview
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleParse(log.id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1 text-xs text-cyan-300 hover:bg-cyan-500/20"
                  >
                    <Play className="h-3.5 w-3.5" /> Parse
                  </button>
                  <button
                    type="button"
                    disabled={busy}
                    onClick={() => void handleDeleteLog(log.id)}
                    className="rounded-lg border border-red-500/30 p-1 text-red-300 hover:bg-red-500/15"
                    aria-label={`Delete ${log.filename}`}
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </li>
            ))}
          </ul>
        )}

        {preview && (
          <div className="mt-4 rounded-lg border border-slate-700 bg-[#090d14] p-4">
            <div className="flex items-center justify-between">
              <p className="text-xs font-medium text-slate-300">
                Redacted preview: {preview.filename} {preview.truncated ? "(truncated)" : ""}
              </p>
              <button
                type="button"
                onClick={() => setPreview(null)}
                className="text-xs text-slate-400 hover:text-white"
              >
                Close
              </button>
            </div>
            <pre className="mt-2 max-h-72 overflow-auto whitespace-pre-wrap font-mono text-xs text-slate-300">
              {preview.preview}
            </pre>
          </div>
        )}

        {lastParsed && (
          <div className="mt-4 rounded-lg border border-cyan-500/30 bg-cyan-500/5 p-4 text-xs text-slate-200">
            <p className="font-semibold text-cyan-300">Latest Deterministic Parse Result</p>
            <p className="mt-1 text-slate-400">
              Lines: {lastParsed.non_empty_lines} · Severities:{" "}
              {JSON.stringify(lastParsed.severity_counts)} · HTTP:{" "}
              {JSON.stringify(lastParsed.http_status_counts)}
            </p>
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-white">
            Similar Past Incidents ({similar?.matches.length ?? 0})
          </h2>
          {similar && (
            <span className="rounded border border-slate-700 bg-[#0b1019] px-2 py-0.5 text-[10px] font-medium text-slate-400">
              Mode: {similar.retrieval_mode}
            </span>
          )}
        </div>
        {!similar || similar.matches.length === 0 ? (
          <p className="mt-3 text-xs text-slate-500">
            {similar?.note ??
              "No resolved similar incidents or archived post-mortems matched in this project."}
          </p>
        ) : (
          <ul className="mt-4 grid gap-3 md:grid-cols-2">
            {similar.matches.map((match) => (
              <li
                key={`${match.source}-${match.citation_label}`}
                className="rounded-lg border border-slate-800 bg-[#0b1019] p-3 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="font-mono text-[11px] text-cyan-300">
                    {match.citation_label}
                  </span>
                  <span className="text-[11px] text-slate-400">
                    score {match.score.toFixed(2)} · {match.status ?? "archived"}
                  </span>
                </div>
                <p className="mt-1.5 font-medium text-slate-100">
                  {match.incident_id ? (
                    <Link
                      href={`/incidents/${match.incident_id}`}
                      className="hover:text-cyan-300 hover:underline"
                    >
                      {match.title}
                    </Link>
                  ) : (
                    match.title
                  )}
                </p>
                {match.matched_terms.length > 0 && (
                  <p className="mt-1 text-[11px] text-slate-500">
                    Matched: {match.matched_terms.slice(0, 6).join(", ")}
                  </p>
                )}
                <p className="mt-1.5 line-clamp-3 whitespace-pre-wrap text-[11px] text-slate-300">
                  {match.excerpt}
                </p>
              </li>
            ))}
          </ul>
        )}
      </section>

      <section className="grid gap-6 lg:grid-cols-2">
        <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
          <h2 className="text-sm font-semibold text-white">Evidence ({evidence.length})</h2>
          {evidence.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">
              No evidence yet. Click &quot;Parse&quot; on an uploaded log to extract facts.
            </p>
          ) : (
            <ul className="mt-4 space-y-3">
              {evidence.map((item) => (
                <li
                  key={item.id}
                  className="rounded-lg border border-slate-800 bg-[#0b1019] p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-cyan-300">{item.source_reference}</span>
                    {Boolean(item.metadata_json.simulated) && (
                      <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-300">
                        Simulated
                      </span>
                    )}
                  </div>
                  <p className="mt-1.5 whitespace-pre-wrap font-mono text-[11px] text-slate-300">
                    {item.excerpt}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
          <h2 className="text-sm font-semibold text-white">Timeline ({events.length})</h2>
          {events.length === 0 ? (
            <p className="mt-3 text-xs text-slate-500">No events recorded yet.</p>
          ) : (
            <ul className="mt-4 space-y-3">
              {events.map((ev) => (
                <li
                  key={ev.id}
                  className="rounded-lg border border-slate-800 bg-[#0b1019] p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-slate-200">{ev.event_type}</span>
                    <span className="text-[11px] text-slate-500">
                      {new Date(ev.created_at).toLocaleString()}
                    </span>
                  </div>
                  <p className="mt-1 text-slate-400">{ev.message}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  );
}

export default function IncidentDetailPage() {
  return (
    <AuthGuard>
      <IncidentDetailContent />
    </AuthGuard>
  );
}
