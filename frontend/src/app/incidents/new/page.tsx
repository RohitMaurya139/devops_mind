"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, ArrowLeft, ShieldAlert } from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import {
  createIncident,
  createProject,
  listProjects,
  parseLogFile,
  pasteLogText,
  uploadLogFile,
  type IncidentSeverity,
  type ProjectResponse,
} from "@/lib/api/client";

function NewIncidentContent() {
  const router = useRouter();
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [projectId, setProjectId] = useState("");
  const [newProjectName, setNewProjectName] = useState("");
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  const [service, setService] = useState("");
  const [environment, setEnvironment] = useState("staging");
  const [severity, setSeverity] = useState<IncidentSeverity>("high");
  const [logMode, setLogMode] = useState<"none" | "paste" | "upload">("none");
  const [pastedLog, setPastedLog] = useState("");
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void listProjects()
      .then((list) => {
        setProjects(list);
        if (list.length > 0) {
          setProjectId(list[0].id);
        }
      })
      .catch((err) => setError(err instanceof Error ? err.message : "Failed to load projects."));
  }, []);

  async function handleQuickProject() {
    if (!newProjectName.trim()) return;
    setError(null);
    try {
      const created = await createProject({ name: newProjectName.trim() });
      setProjects((prev) => [...prev, created]);
      setProjectId(created.id);
      setNewProjectName("");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create project.");
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    if (!projectId) {
      setError("Please select or create a project first.");
      return;
    }
    setSubmitting(true);
    try {
      const incident = await createIncident({
        project_id: projectId,
        title: title.trim(),
        description: description.trim(),
        service: service.trim(),
        environment: environment.trim() || "staging",
        severity,
      });

      if (logMode === "paste" && pastedLog.trim()) {
        const log = await pasteLogText(incident.id, {
          filename: "pasted.log",
          content: pastedLog,
        });
        await parseLogFile(incident.id, log.id);
      } else if (logMode === "upload" && selectedFile) {
        const log = await uploadLogFile(incident.id, selectedFile);
        await parseLogFile(incident.id, log.id);
      }

      router.push(`/incidents/${incident.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create incident.");
      setSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-3xl space-y-5">
      <Link
        href="/incidents"
        className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-cyan-300"
      >
        <ArrowLeft className="h-3.5 w-3.5" /> Back to Incidents
      </Link>

      <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <h1 className="text-xl font-semibold text-white">Create Incident</h1>
        <p className="mt-1 text-sm text-slate-400">
          Submit incident details and optionally attach or paste logs for deterministic parsing.
        </p>

        <div className="mt-4 flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
          <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
          <span>
            Secrets are redacted before storage, but do <strong>not</strong> submit confidential
            production logs or PII — future LLM steps use free-tier APIs that may review prompts.
          </span>
        </div>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-200"
          >
            <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label htmlFor="project" className="block text-xs font-medium text-slate-300">
                Project
              </label>
              <select
                id="project"
                required
                value={projectId}
                onChange={(e) => setProjectId(e.target.value)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
              >
                {projects.length === 0 && <option value="">No projects yet</option>}
                {projects.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.name}
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="new-project" className="block text-xs font-medium text-slate-300">
                Quick-create project <span className="text-slate-500">(optional)</span>
              </label>
              <div className="mt-1 flex gap-2">
                <input
                  id="new-project"
                  type="text"
                  value={newProjectName}
                  onChange={(e) => setNewProjectName(e.target.value)}
                  placeholder="My Service"
                  className="flex-1 rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
                />
                <button
                  type="button"
                  onClick={() => void handleQuickProject()}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-200 hover:bg-slate-700"
                >
                  Add
                </button>
              </div>
            </div>
          </div>

          <div>
            <label htmlFor="title" className="block text-xs font-medium text-slate-300">
              Incident title
            </label>
            <input
              id="title"
              type="text"
              required
              maxLength={240}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Node.js API returning HTTP 500 after latest deploy"
              className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div>
            <label htmlFor="description" className="block text-xs font-medium text-slate-300">
              Description
            </label>
            <textarea
              id="description"
              required
              rows={3}
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Describe symptoms, recent deployments, and affected endpoints."
              className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
            />
          </div>

          <div className="grid gap-4 sm:grid-cols-3">
            <div>
              <label htmlFor="service" className="block text-xs font-medium text-slate-300">
                Service
              </label>
              <input
                id="service"
                type="text"
                required
                value={service}
                onChange={(e) => setService(e.target.value)}
                placeholder="orders-api"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="environment" className="block text-xs font-medium text-slate-300">
                Environment
              </label>
              <input
                id="environment"
                type="text"
                required
                value={environment}
                onChange={(e) => setEnvironment(e.target.value)}
                placeholder="staging"
                className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
              />
            </div>

            <div>
              <label htmlFor="severity" className="block text-xs font-medium text-slate-300">
                Severity
              </label>
              <select
                id="severity"
                value={severity}
                onChange={(e) => setSeverity(e.target.value as IncidentSeverity)}
                className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
                <option value="critical">Critical</option>
              </select>
            </div>
          </div>

          <div className="rounded-lg border border-slate-800 bg-[#0b1019] p-4">
            <p className="text-xs font-medium text-slate-300">Attach logs (optional)</p>
            <div className="mt-2 flex gap-2">
              {(["none", "paste", "upload"] as const).map((mode) => (
                <button
                  key={mode}
                  type="button"
                  onClick={() => setLogMode(mode)}
                  className={`rounded-lg px-3 py-1.5 text-xs font-medium capitalize transition ${
                    logMode === mode
                      ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/40"
                      : "bg-slate-800 text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {mode === "none" ? "No log yet" : mode === "paste" ? "Paste text" : "Upload file"}
                </button>
              ))}
            </div>

            {logMode === "paste" && (
              <textarea
                rows={5}
                value={pastedLog}
                onChange={(e) => setPastedLog(e.target.value)}
                placeholder="Paste .log / .txt lines here..."
                className="mt-3 w-full rounded-lg border border-slate-700 bg-[#090d14] p-3 font-mono text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
              />
            )}

            {logMode === "upload" && (
              <div className="mt-3">
                <input
                  type="file"
                  accept=".log,.txt,text/plain"
                  onChange={(e) => setSelectedFile(e.target.files?.[0] ?? null)}
                  className="text-xs text-slate-300 file:mr-3 file:rounded-lg file:border-0 file:bg-slate-800 file:px-3 file:py-1.5 file:text-xs file:font-medium file:text-slate-200 hover:file:bg-slate-700"
                />
                <p className="mt-1 text-[11px] text-slate-500">
                  Allowed: UTF-8 <code>.log</code> or <code>.txt</code> files up to 5 MB.
                </p>
              </div>
            )}
          </div>

          <div className="flex items-center justify-end gap-3 pt-2">
            <Link
              href="/incidents"
              className="rounded-lg border border-slate-700 px-4 py-2 text-xs font-medium text-slate-300 hover:bg-slate-800"
            >
              Cancel
            </Link>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-cyan-500 px-5 py-2 text-sm font-medium text-slate-950 transition hover:bg-cyan-400 disabled:opacity-60"
            >
              {submitting ? "Saving..." : "Create Incident"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}

export default function NewIncidentPage() {
  return (
    <AuthGuard>
      <NewIncidentContent />
    </AuthGuard>
  );
}
