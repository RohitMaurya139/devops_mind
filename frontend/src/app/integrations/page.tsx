"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AlertCircle, GitBranch, ShieldCheck, Trash2 } from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import {
  connectGitHubIntegration,
  deleteIntegration,
  getHealthAllowlist,
  listIntegrations,
  listProjects,
  type AllowlistStatusResponse,
  type IntegrationResponse,
  type ProjectResponse,
} from "@/lib/api/client";

function IntegrationsContent() {
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [projectId, setProjectId] = useState("");
  const [allowlist, setAllowlist] = useState<AllowlistStatusResponse | null>(null);
  const [integrations, setIntegrations] = useState<IntegrationResponse[]>([]);
  const [displayName, setDisplayName] = useState("");
  const [repository, setRepository] = useState("");
  const [tokenEnvVar, setTokenEnvVar] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const loadData = useCallback(async (pid: string) => {
    setLoading(true);
    setError(null);
    try {
      const [allowData, intData] = await Promise.all([
        getHealthAllowlist(),
        pid ? listIntegrations(pid) : Promise.resolve([]),
      ]);
      setAllowlist(allowData);
      setIntegrations(intData);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load integrations.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void listProjects()
      .then((list) => {
        setProjects(list);
        const firstId = list[0]?.id ?? "";
        setProjectId(firstId);
        void loadData(firstId);
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load projects.");
        setLoading(false);
      });
  }, [loadData]);

  async function handleConnect(event: FormEvent) {
    event.preventDefault();
    if (!projectId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await connectGitHubIntegration({
        project_id: projectId,
        display_name: displayName.trim(),
        repository: repository.trim(),
        token_env_var: tokenEnvVar.trim() || undefined,
      });
      setDisplayName("");
      setRepository("");
      setTokenEnvVar("");
      setNotice("Connected read-only GitHub repository metadata (no plaintext token stored).");
      await loadData(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not connect integration.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(id: string) {
    setBusy(true);
    setError(null);
    try {
      await deleteIntegration(id);
      await loadData(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not remove integration.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Integrations</h1>
          <p className="mt-1 text-sm text-slate-400">
            Configure read-only GitHub repository references and inspect SSRF allowlist guardrails.
          </p>
        </div>
        <select
          aria-label="Select project"
          value={projectId}
          onChange={(e) => {
            setProjectId(e.target.value);
            void loadData(e.target.value);
          }}
          className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
        >
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      </div>

      {notice && (
        <div className="rounded-lg border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
          {notice}
        </div>
      )}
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
        <div className="flex items-center gap-2">
          <ShieldCheck className="h-4 w-4 text-cyan-400" />
          <h2 className="text-sm font-semibold text-white">SSRF Health-Check Allowlist</h2>
        </div>
        {allowlist ? (
          <div className="mt-3 text-xs text-slate-400">
            <p>{allowlist.note}</p>
            {allowlist.allowed_hosts.length > 0 && (
              <div className="mt-3 flex flex-wrap gap-2">
                {allowlist.allowed_hosts.map((host) => (
                  <span
                    key={host}
                    className="rounded border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 font-mono text-cyan-300"
                  >
                    {host}
                  </span>
                ))}
              </div>
            )}
          </div>
        ) : (
          <p className="mt-2 text-xs text-slate-500">Loading allowlist status...</p>
        )}
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <h2 className="text-sm font-semibold text-white">Connect GitHub Repository (Read-Only)</h2>
        <p className="mt-1 text-xs text-slate-400">
          For security, never paste raw tokens here — supply only an optional backend environment
          variable <strong>name</strong> (e.g. <code className="text-slate-300">GITHUB_TOKEN</code>).
        </p>

        <form onSubmit={(e) => void handleConnect(e)} className="mt-4 grid gap-3 sm:grid-cols-3">
          <input
            type="text"
            required
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="Orders API Repo"
            aria-label="Display name"
            className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <input
            type="text"
            required
            value={repository}
            onChange={(e) => setRepository(e.target.value)}
            placeholder="owner/repo"
            aria-label="Repository"
            className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <input
            type="text"
            value={tokenEnvVar}
            onChange={(e) => setTokenEnvVar(e.target.value)}
            placeholder="GITHUB_TOKEN (env name, optional)"
            aria-label="Token environment variable name"
            className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <div className="sm:col-span-3">
            <button
              type="submit"
              disabled={busy || !projectId}
              className="rounded-lg bg-cyan-500 px-4 py-2 text-xs font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              Connect Repository
            </button>
          </div>
        </form>
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <h2 className="text-sm font-semibold text-white">
          Connected Integrations ({integrations.length})
        </h2>
        {loading ? (
          <p className="mt-3 text-xs text-slate-400">Loading...</p>
        ) : integrations.length === 0 ? (
          <p className="mt-3 text-xs text-slate-500">No integrations configured yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-800">
            {integrations.map((item) => (
              <li key={item.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="flex items-center gap-2.5">
                  <GitBranch className="h-4 w-4 text-cyan-400" />
                  <div>
                    <p className="text-sm font-medium text-slate-100">{item.display_name}</p>
                    <p className="text-xs text-slate-500">
                      {item.provider} · {String(item.configuration_json.repository ?? "")} ·{" "}
                      {item.has_secret_reference ? "Env token ref configured" : "Public / no token"}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleDelete(item.id)}
                  className="rounded-lg border border-red-500/30 p-1.5 text-red-300 hover:bg-red-500/15"
                  aria-label={`Remove ${item.display_name}`}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}

export default function IntegrationsPage() {
  return (
    <AuthGuard>
      <IntegrationsContent />
    </AuthGuard>
  );
}
