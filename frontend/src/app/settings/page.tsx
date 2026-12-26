"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  KeyRound,
  Plus,
  Save,
  Settings2,
  Trash2,
} from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import {
  getLLMModels,
  getLLMProviders,
  listProjectAssignments,
  listProjects,
  probeLLMProvider,
  updateProjectAssignment,
  type AgentAssignmentResponse,
  type FallbackTarget,
  type LLMModelInfo,
  type LLMProviderStatus,
  type ProjectResponse,
  type ProviderProbeResponse,
} from "@/lib/api/client";

const PROVIDERS: Array<"gemini" | "groq" | "nvidia"> = ["gemini", "groq", "nvidia"];

interface RoleDraft {
  provider: "gemini" | "groq" | "nvidia";
  model: string;
  temperature: number;
  fallback_chain: FallbackTarget[];
  required_capabilities: string[];
}

function asProvider(value: string): "gemini" | "groq" | "nvidia" {
  return PROVIDERS.includes(value as "gemini" | "groq" | "nvidia")
    ? (value as "gemini" | "groq" | "nvidia")
    : "gemini";
}

function formatRoleLabel(role: string): string {
  return role
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

function probeBadgeClass(status: ProviderProbeResponse["status"]): string {
  if (status === "healthy") {
    return "border-emerald-500/40 bg-emerald-500/10 text-emerald-300";
  }
  if (status === "rate_limited") {
    return "border-amber-500/40 bg-amber-500/10 text-amber-300";
  }
  if (status === "unconfigured") {
    return "border-slate-700 bg-slate-800/70 text-slate-400";
  }
  return "border-red-500/40 bg-red-500/10 text-red-300";
}

function SettingsContent() {
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [selectedProjectId, setSelectedProjectId] = useState<string>("");
  const [providers, setProviders] = useState<LLMProviderStatus[]>([]);
  const [models, setModels] = useState<LLMModelInfo[]>([]);
  const [assignments, setAssignments] = useState<AgentAssignmentResponse[]>([]);
  const [drafts, setDrafts] = useState<Record<string, RoleDraft>>({});
  const [probes, setProbes] = useState<Record<string, ProviderProbeResponse>>({});
  const [probingProvider, setProbingProvider] = useState<string | null>(null);
  const [savingRole, setSavingRole] = useState<string | null>(null);
  const [savedRole, setSavedRole] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const loadAssignments = useCallback(async (projectId: string) => {
    const rows = await listProjectAssignments(projectId);
    setAssignments(rows);
    const nextDrafts: Record<string, RoleDraft> = {};
    for (const row of rows) {
      nextDrafts[row.agent_role] = {
        provider: asProvider(row.provider),
        model: row.model,
        temperature: row.temperature,
        fallback_chain: row.fallback_chain.map((f) => ({ ...f })),
        required_capabilities: [...row.required_capabilities],
      };
    }
    setDrafts(nextDrafts);
  }, []);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const [provRows, modelRows, projectRows] = await Promise.all([
          getLLMProviders(),
          getLLMModels(),
          listProjects(),
        ]);
        if (!active) return;
        setProviders(provRows);
        setModels(modelRows);
        setProjects(projectRows);
        if (projectRows[0]) {
          setSelectedProjectId(projectRows[0].id);
          await loadAssignments(projectRows[0].id);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Could not load LLM settings.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [loadAssignments]);

  function modelsFor(provider: string): LLMModelInfo[] {
    return models.filter((m) => m.provider === provider);
  }

  function defaultModelFor(provider: string): string {
    return (
      providers.find((p) => p.provider === provider)?.default_model ??
      modelsFor(provider)[0]?.model ??
      ""
    );
  }

  async function handleProjectChange(projectId: string) {
    setSelectedProjectId(projectId);
    setError(null);
    setSavedRole(null);
    try {
      await loadAssignments(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load project assignments.");
    }
  }

  async function handleProbe(provider: "gemini" | "groq" | "nvidia") {
    setProbingProvider(provider);
    setError(null);
    try {
      const result = await probeLLMProvider(provider);
      setProbes((prev) => ({ ...prev, [provider]: result }));
    } catch (err) {
      setError(err instanceof Error ? err.message : `Probe failed for ${provider}.`);
    } finally {
      setProbingProvider(null);
    }
  }

  function updateDraft(role: string, updater: (prev: RoleDraft) => RoleDraft) {
    setSavedRole((prev) => (prev === role ? null : prev));
    setDrafts((prev) => {
      const current = prev[role];
      if (!current) return prev;
      return { ...prev, [role]: updater(current) };
    });
  }

  function moveFallback(role: string, index: number, direction: -1 | 1) {
    updateDraft(role, (prev) => {
      const target = index + direction;
      if (target < 0 || target >= prev.fallback_chain.length) return prev;
      const next = [...prev.fallback_chain];
      const [item] = next.splice(index, 1);
      next.splice(target, 0, item);
      return { ...prev, fallback_chain: next };
    });
  }

  function addFallback(role: string) {
    updateDraft(role, (prev) => {
      if (prev.fallback_chain.length >= 5) return prev;
      const unused =
        PROVIDERS.find(
          (p) => p !== prev.provider && !prev.fallback_chain.some((f) => f.provider === p),
        ) ?? PROVIDERS[0];
      return {
        ...prev,
        fallback_chain: [...prev.fallback_chain, { provider: unused, model: defaultModelFor(unused) }],
      };
    });
  }

  async function handleSaveRole(role: string) {
    if (!selectedProjectId) return;
    const draft = drafts[role];
    if (!draft) return;
    setSavingRole(role);
    setError(null);
    setSavedRole(null);
    try {
      const capMap: Record<string, boolean> = {};
      for (const cap of draft.required_capabilities) {
        capMap[cap] = true;
      }
      const updated = await updateProjectAssignment(selectedProjectId, role, {
        provider: draft.provider,
        model: draft.model,
        temperature: draft.temperature,
        fallback_chain: draft.fallback_chain,
        required_capabilities: capMap,
      });
      setAssignments((prev) =>
        prev.map((item) => (item.agent_role === role ? updated : item)),
      );
      setSavedRole(role);
    } catch (err) {
      setError(err instanceof Error ? err.message : `Failed to save ${role} assignment.`);
    } finally {
      setSavingRole(null);
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Settings2 className="h-5 w-5 text-cyan-400" />
            <h1 className="text-xl font-semibold text-white">
              Settings &amp; LLM Provider Configuration
            </h1>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Verify provider connectivity explicitly, inspect masked key flags, and configure
            per-agent model bindings with fallback order.
          </p>
        </div>

        {projects.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor="settings-project" className="text-xs text-slate-400">
              Project
            </label>
            <select
              id="settings-project"
              value={selectedProjectId}
              onChange={(e) => void handleProjectChange(e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
            >
              {projects.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
          </div>
        )}
      </header>

      <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <span>
          <strong>Secret safety &amp; honesty:</strong> API keys stay exclusively in backend{" "}
          <code className="font-mono">.env</code> and are never sent to the browser. Connectivity
          remains <code className="font-mono">not_probed</code> until you click{" "}
          <strong>Probe Connectivity</strong>.
        </span>
      </div>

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
        <h2 className="text-sm font-semibold text-white">Cloud Free-Tier Providers</h2>
        <p className="mt-1 text-xs text-slate-400">
          No Ollama or local LLM downloads required. Zero-budget free-tier APIs only.
        </p>

        {loading ? (
          <p className="mt-4 text-xs text-slate-500">Loading provider status...</p>
        ) : (
          <div className="mt-4 grid gap-4 md:grid-cols-3">
            {providers.map((prov) => {
              const typedProv = asProvider(prov.provider);
              const probe = probes[typedProv];
              const isProbing = probingProvider === typedProv;
              return (
                <article
                  key={prov.provider}
                  className="rounded-lg border border-slate-800 bg-[#0b1019] p-4 text-xs"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-sm font-semibold uppercase text-white">
                        {prov.provider}
                      </h3>
                      <p className="mt-0.5 font-mono text-[11px] text-slate-400">
                        default: {prov.default_model}
                      </p>
                    </div>
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-2 py-0.5 text-[10px] font-medium ${
                        prov.configured
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                          : "border-slate-700 bg-slate-800/70 text-slate-400"
                      }`}
                    >
                      <KeyRound className="h-3 w-3" />
                      {prov.configured ? "Key configured" : "Not set"}
                    </span>
                  </div>

                  <div className="mt-3 rounded border border-slate-800 bg-[#090d14] p-2.5 text-[11px]">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-slate-500">Connectivity</span>
                      {probe ? (
                        <span
                          className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${probeBadgeClass(probe.status)}`}
                        >
                          {probe.status}
                        </span>
                      ) : (
                        <span className="font-mono text-slate-400">
                          {prov.connectivity_status}
                        </span>
                      )}
                    </div>
                    {probe && (
                      <div className="mt-1.5 space-y-1 text-slate-400">
                        <p>
                          Latency:{" "}
                          <span className="font-mono text-slate-200">
                            {probe.latency_ms !== null ? `${probe.latency_ms} ms` : "N/A"}
                          </span>
                        </p>
                        <p className="text-slate-300">{probe.safe_message}</p>
                        <p className="text-[10px] text-slate-500">
                          Probed {new Date(probe.probed_at).toLocaleString()}
                        </p>
                      </div>
                    )}
                  </div>

                  <button
                    type="button"
                    disabled={isProbing}
                    onClick={() => void handleProbe(typedProv)}
                    className="mt-3 inline-flex w-full items-center justify-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 disabled:opacity-50"
                  >
                    <Activity className="h-3.5 w-3.5" />
                    {isProbing ? "Probing..." : "Probe Connectivity"}
                  </button>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <h2 className="text-sm font-semibold text-white">Per-Agent Model Assignments</h2>
        <p className="mt-1 text-xs text-slate-400">
          Precedence: database override → environment variable → registry default. Fallbacks are
          capability-checked automatically before switching providers.
        </p>

        {loading ? (
          <p className="mt-4 text-xs text-slate-500">Loading agent assignments...</p>
        ) : assignments.length === 0 ? (
          <p className="mt-4 text-xs text-slate-500">No project available to configure.</p>
        ) : (
          <div className="mt-4 space-y-4">
            {assignments.map((row) => {
              const draft = drafts[row.agent_role];
              if (!draft) return null;
              const provModels = modelsFor(draft.provider);
              const isSaving = savingRole === row.agent_role;
              const justSaved = savedRole === row.agent_role;
              return (
                <article
                  key={row.agent_role}
                  className="rounded-lg border border-slate-800 bg-[#0b1019] p-4 text-xs space-y-3"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-white">
                        {formatRoleLabel(row.agent_role)}
                      </h3>
                      <span className="rounded border border-slate-700 bg-[#090d14] px-1.5 py-0.5 font-mono text-[10px] text-slate-400">
                        source: {row.source}
                      </span>
                      {draft.required_capabilities.map((cap) => (
                        <span
                          key={cap}
                          className="rounded border border-cyan-500/30 bg-cyan-500/10 px-1.5 py-0.5 text-[10px] text-cyan-300"
                        >
                          {cap}
                        </span>
                      ))}
                    </div>
                    <div className="flex items-center gap-2">
                      {justSaved && (
                        <span className="inline-flex items-center gap-1 text-[11px] text-emerald-300">
                          <CheckCircle2 className="h-3.5 w-3.5" /> Saved
                        </span>
                      )}
                      <button
                        type="button"
                        disabled={isSaving}
                        onClick={() => void handleSaveRole(row.agent_role)}
                        className="inline-flex items-center gap-1 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
                      >
                        <Save className="h-3.5 w-3.5" />
                        {isSaving ? "Saving..." : "Save"}
                      </button>
                    </div>
                  </div>

                  <div className="grid gap-3 md:grid-cols-3">
                    <div>
                      <label className="text-[11px] text-slate-400">Primary Provider</label>
                      <select
                        aria-label={`${row.agent_role} primary provider`}
                        value={draft.provider}
                        onChange={(e) => {
                          const nextProv = asProvider(e.target.value);
                          updateDraft(row.agent_role, (prev) => ({
                            ...prev,
                            provider: nextProv,
                            model: defaultModelFor(nextProv),
                          }));
                        }}
                        className="mt-1 w-full rounded border border-slate-700 bg-[#090d14] px-2 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                      >
                        {PROVIDERS.map((p) => (
                          <option key={p} value={p}>
                            {p.toUpperCase()}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div>
                      <label className="text-[11px] text-slate-400">Primary Model</label>
                      <select
                        aria-label={`${row.agent_role} primary model`}
                        value={draft.model}
                        onChange={(e) =>
                          updateDraft(row.agent_role, (prev) => ({
                            ...prev,
                            model: e.target.value,
                          }))
                        }
                        className="mt-1 w-full rounded border border-slate-700 bg-[#090d14] px-2 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                      >
                        {provModels.map((m) => (
                          <option key={m.model} value={m.model}>
                            {m.display_name}
                          </option>
                        ))}
                        {!provModels.some((m) => m.model === draft.model) && draft.model && (
                          <option value={draft.model}>{draft.model}</option>
                        )}
                      </select>
                    </div>
                    <div>
                      <label className="flex items-center justify-between text-[11px] text-slate-400">
                        <span>Temperature</span>
                        <span className="font-mono text-slate-200">
                          {draft.temperature.toFixed(1)}
                        </span>
                      </label>
                      <input
                        type="range"
                        min={0}
                        max={1}
                        step={0.1}
                        aria-label={`${row.agent_role} temperature`}
                        value={draft.temperature}
                        onChange={(e) =>
                          updateDraft(row.agent_role, (prev) => ({
                            ...prev,
                            temperature: parseFloat(e.target.value),
                          }))
                        }
                        className="mt-2.5 w-full accent-cyan-400"
                      />
                    </div>
                  </div>

                  <div className="border-t border-slate-800 pt-3">
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-medium text-slate-400">
                        Fallback Order ({draft.fallback_chain.length}/5)
                      </span>
                      <button
                        type="button"
                        disabled={draft.fallback_chain.length >= 5}
                        onClick={() => addFallback(row.agent_role)}
                        className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-800 px-2 py-1 text-[11px] text-slate-200 hover:bg-slate-700 disabled:opacity-50"
                      >
                        <Plus className="h-3 w-3" /> Add Fallback
                      </button>
                    </div>

                    {draft.fallback_chain.length === 0 ? (
                      <p className="mt-2 text-[11px] text-slate-500">
                        No fallbacks configured for this role.
                      </p>
                    ) : (
                      <ul className="mt-2 space-y-2">
                        {draft.fallback_chain.map((fb, idx) => {
                          const fbModels = modelsFor(fb.provider);
                          return (
                            <li
                              key={`${row.agent_role}-fb-${idx}`}
                              className="flex flex-wrap items-center gap-2 rounded border border-slate-800 bg-[#090d14] p-2"
                            >
                              <span className="w-6 font-mono text-[10px] text-slate-500">
                                #{idx + 1}
                              </span>
                              <select
                                aria-label={`${row.agent_role} fallback ${idx + 1} provider`}
                                value={fb.provider}
                                onChange={(e) => {
                                  const nextProv = asProvider(e.target.value);
                                  updateDraft(row.agent_role, (prev) => ({
                                    ...prev,
                                    fallback_chain: prev.fallback_chain.map((item, i) =>
                                      i === idx
                                        ? { provider: nextProv, model: defaultModelFor(nextProv) }
                                        : item,
                                    ),
                                  }));
                                }}
                                className="rounded border border-slate-700 bg-[#0b1019] px-2 py-1 text-[11px] text-slate-200"
                              >
                                {PROVIDERS.map((p) => (
                                  <option key={p} value={p}>
                                    {p.toUpperCase()}
                                  </option>
                                ))}
                              </select>
                              <select
                                aria-label={`${row.agent_role} fallback ${idx + 1} model`}
                                value={fb.model}
                                onChange={(e) =>
                                  updateDraft(row.agent_role, (prev) => ({
                                    ...prev,
                                    fallback_chain: prev.fallback_chain.map((item, i) =>
                                      i === idx ? { ...item, model: e.target.value } : item,
                                    ),
                                  }))
                                }
                                className="min-w-48 flex-1 rounded border border-slate-700 bg-[#0b1019] px-2 py-1 text-[11px] text-slate-200"
                              >
                                {fbModels.map((m) => (
                                  <option key={m.model} value={m.model}>
                                    {m.display_name}
                                  </option>
                                ))}
                                {!fbModels.some((m) => m.model === fb.model) && fb.model && (
                                  <option value={fb.model}>{fb.model}</option>
                                )}
                              </select>
                              <button
                                type="button"
                                disabled={idx === 0}
                                onClick={() => moveFallback(row.agent_role, idx, -1)}
                                aria-label={`Move fallback ${idx + 1} up`}
                                className="rounded border border-slate-700 p-1 text-slate-400 hover:text-white disabled:opacity-40"
                              >
                                <ArrowUp className="h-3 w-3" />
                              </button>
                              <button
                                type="button"
                                disabled={idx === draft.fallback_chain.length - 1}
                                onClick={() => moveFallback(row.agent_role, idx, 1)}
                                aria-label={`Move fallback ${idx + 1} down`}
                                className="rounded border border-slate-700 p-1 text-slate-400 hover:text-white disabled:opacity-40"
                              >
                                <ArrowDown className="h-3 w-3" />
                              </button>
                              <button
                                type="button"
                                onClick={() =>
                                  updateDraft(row.agent_role, (prev) => ({
                                    ...prev,
                                    fallback_chain: prev.fallback_chain.filter((_, i) => i !== idx),
                                  }))
                                }
                                aria-label={`Remove fallback ${idx + 1}`}
                                className="rounded border border-red-500/30 p-1 text-red-300 hover:bg-red-500/15"
                              >
                                <Trash2 className="h-3 w-3" />
                              </button>
                            </li>
                          );
                        })}
                      </ul>
                    )}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>
    </div>
  );
}

export default function SettingsPage() {
  return (
    <AuthGuard>
      <SettingsContent />
    </AuthGuard>
  );
}
