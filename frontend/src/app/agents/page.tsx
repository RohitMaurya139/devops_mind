"use client";

import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  AlertCircle,
  BarChart3,
  Cpu,
  Play,
  RefreshCw,
} from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import {
  getBenchmarkSuite,
  getLLMProviders,
  getProjectEvaluationDetail,
  listProjectEvaluations,
  listProjects,
  listProjectTraces,
  runProjectEvaluation,
  type BenchmarkSuiteResponse,
  type EvaluationRunDetailResponse,
  type EvaluationRunResponse,
  type LLMCallTraceResponse,
  type LLMProviderStatus,
  type PlaygroundTarget,
  type ProjectResponse,
} from "@/lib/api/client";

const PROVIDERS: Array<"gemini" | "groq" | "nvidia"> = ["gemini", "groq", "nvidia"];

function fmtNum(val: number | null | undefined, digits = 2): string {
  if (val === null || val === undefined) return "N/A";
  return Number.isInteger(val) ? String(val) : val.toFixed(digits);
}

function fmtFlag(val: boolean | null): string {
  if (val === null) return "N/A";
  return val ? "OK" : "Fail";
}

function AgentsContent() {
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [projectId, setProjectId] = useState("");
  const [providers, setProviders] = useState<LLMProviderStatus[]>([]);
  const [selectedProviders, setSelectedProviders] = useState<
    Array<"gemini" | "groq" | "nvidia">
  >(["gemini", "groq"]);
  const [suite, setSuite] = useState<BenchmarkSuiteResponse | null>(null);
  const [traces, setTraces] = useState<LLMCallTraceResponse[]>([]);
  const [evalRuns, setEvalRuns] = useState<EvaluationRunResponse[]>([]);
  const [activeRun, setActiveRun] = useState<EvaluationRunDetailResponse | null>(null);
  const [sourceFilter, setSourceFilter] = useState<string>("");
  const [providerFilter, setProviderFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [runningEval, setRunningEval] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadTraces = useCallback(
    async (pid: string, source: string, provider: string) => {
      const rows = await listProjectTraces(pid, {
        source: source || undefined,
        provider: provider || undefined,
        limit: 50,
      });
      setTraces(rows);
    },
    [],
  );

  const loadEvaluations = useCallback(async (pid: string) => {
    const runs = await listProjectEvaluations(pid);
    setEvalRuns(runs);
    if (runs[0]) {
      setActiveRun(await getProjectEvaluationDetail(pid, runs[0].id));
    } else {
      setActiveRun(null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    async function init() {
      try {
        const [projectRows, provRows, suiteData] = await Promise.all([
          listProjects(),
          getLLMProviders(),
          getBenchmarkSuite(),
        ]);
        if (!active) return;
        setProjects(projectRows);
        setProviders(provRows);
        setSuite(suiteData);
        if (projectRows[0]) {
          const pid = projectRows[0].id;
          setProjectId(pid);
          await Promise.all([loadTraces(pid, "", ""), loadEvaluations(pid)]);
        }
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Failed to load trace view.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void init();
    return () => {
      active = false;
    };
  }, [loadTraces, loadEvaluations]);

  async function handleProjectChange(pid: string) {
    setProjectId(pid);
    setError(null);
    try {
      await Promise.all([loadTraces(pid, sourceFilter, providerFilter), loadEvaluations(pid)]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to switch project.");
    }
  }

  async function handleFilterChange(nextSource: string, nextProvider: string) {
    setSourceFilter(nextSource);
    setProviderFilter(nextProvider);
    if (!projectId) return;
    setError(null);
    try {
      await loadTraces(projectId, nextSource, nextProvider);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to filter traces.");
    }
  }

  function toggleProvider(provider: "gemini" | "groq" | "nvidia") {
    setSelectedProviders((prev) =>
      prev.includes(provider) ? prev.filter((p) => p !== provider) : [...prev, provider],
    );
  }

  async function handleRunBenchmark() {
    if (!projectId || selectedProviders.length === 0) return;
    setRunningEval(true);
    setError(null);
    try {
      const targets: PlaygroundTarget[] = selectedProviders.map((provider) => ({
        provider,
        model: providers.find((p) => p.provider === provider)?.default_model ?? "",
      }));
      const detail = await runProjectEvaluation(projectId, { targets, temperature: 0.0 });
      setActiveRun(detail);
      await Promise.all([
        loadEvaluations(projectId),
        loadTraces(projectId, sourceFilter, providerFilter),
      ]);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Benchmark evaluation failed.");
    } finally {
      setRunningEval(false);
    }
  }

  async function handleSelectRun(runId: string) {
    if (!projectId) return;
    setError(null);
    try {
      setActiveRun(await getProjectEvaluationDetail(projectId, runId));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load evaluation run details.");
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <Cpu className="h-5 w-5 text-cyan-400" />
            <h1 className="text-xl font-semibold text-white">
              Agents, Execution Traces &amp; Evaluations
            </h1>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Inspect Multi-LLM call traces, provider fallback switches, latencies, nullable token
            counts, and reproducible synthetic benchmark history.
          </p>
        </div>
        {projects.length > 0 && (
          <div className="flex items-center gap-2">
            <label htmlFor="agents-project" className="text-xs text-slate-400">
              Project
            </label>
            <select
              id="agents-project"
              value={projectId}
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

      {error && (
        <div
          role="alert"
          className="flex items-start gap-2 rounded-lg border border-red-500/30 bg-red-500/10 p-3 text-xs text-red-200"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
          <span>{error}</span>
        </div>
      )}

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <BarChart3 className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-white">
              Benchmark Evaluations
              {suite && (
                <span className="ml-2 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                  {suite.suite_version} · {suite.case_count} synthetic cases
                </span>
              )}
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {PROVIDERS.map((prov) => {
              const checked = selectedProviders.includes(prov);
              return (
                <button
                  key={prov}
                  type="button"
                  onClick={() => toggleProvider(prov)}
                  className={`rounded-lg border px-2.5 py-1 text-xs font-medium uppercase transition ${
                    checked
                      ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-200"
                      : "border-slate-700 bg-[#0b1019] text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {prov}
                </button>
              );
            })}
            <button
              type="button"
              disabled={runningEval || !projectId || selectedProviders.length === 0}
              onClick={() => void handleRunBenchmark()}
              className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3.5 py-1.5 text-xs font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" />
              {runningEval ? "Running Suite..." : "Run Benchmark"}
            </button>
          </div>
        </div>

        {suite && <p className="text-xs text-slate-400">{suite.description}</p>}

        {evalRuns.length === 0 ? (
          <p className="text-xs text-slate-500">
            No benchmark runs stored yet for this project. Select provider(s) and click &quot;Run
            Benchmark&quot;.
          </p>
        ) : (
          <div className="space-y-4">
            <div className="flex flex-wrap gap-2">
              {evalRuns.map((run) => (
                <button
                  key={run.id}
                  type="button"
                  onClick={() => void handleSelectRun(run.id)}
                  className={`rounded-lg border px-3 py-1.5 text-xs transition ${
                    activeRun?.id === run.id
                      ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-200"
                      : "border-slate-700 bg-[#0b1019] text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {run.suite_version} · {run.status} ·{" "}
                  {new Date(run.started_at).toLocaleString()}
                </button>
              ))}
            </div>

            {activeRun && (
              <div className="space-y-3">
                {activeRun.summary_json.note && (
                  <p className="text-[11px] text-slate-500">{activeRun.summary_json.note}</p>
                )}
                {activeRun.summary_json.models && (
                  <div className="grid gap-3 md:grid-cols-3">
                    {Object.entries(activeRun.summary_json.models).map(([modelKey, stats]) => (
                      <article
                        key={modelKey}
                        className="rounded-lg border border-slate-800 bg-[#0b1019] p-3 text-xs"
                      >
                        <p className="font-mono text-[11px] font-semibold text-white">{modelKey}</p>
                        <dl className="mt-2 grid grid-cols-2 gap-x-2 gap-y-1 text-[11px]">
                          <dt className="text-slate-500">Succeeded</dt>
                          <dd className="font-mono text-slate-200">
                            {fmtNum(stats.cases_succeeded, 0)} / {fmtNum(stats.cases_total, 0)}
                          </dd>
                          <dt className="text-slate-500">Classification</dt>
                          <dd className="font-mono text-slate-200">
                            {fmtNum(stats.avg_classification_score)}
                          </dd>
                          <dt className="text-slate-500">Log Quality</dt>
                          <dd className="font-mono text-slate-200">
                            {fmtNum(stats.avg_log_quality_score)}
                          </dd>
                          <dt className="text-slate-500">Reasoning</dt>
                          <dd className="font-mono text-slate-200">
                            {fmtNum(stats.avg_reasoning_score)}
                          </dd>
                          <dt className="text-slate-500">Grounding</dt>
                          <dd className="font-mono text-slate-200">
                            {fmtNum(stats.avg_grounding_score)}
                          </dd>
                          <dt className="text-slate-500">Citations</dt>
                          <dd className="font-mono text-slate-200">
                            {fmtNum(stats.avg_citation_score)}
                          </dd>
                          <dt className="text-slate-500">Avg Latency</dt>
                          <dd className="font-mono text-slate-200">
                            {stats.avg_latency_ms !== null && stats.avg_latency_ms !== undefined
                              ? `${Math.round(stats.avg_latency_ms)} ms`
                              : "N/A"}
                          </dd>
                          <dt className="text-slate-500">Avg Tokens</dt>
                          <dd className="font-mono text-slate-200">
                            {fmtNum(stats.avg_input_tokens, 0)} /{" "}
                            {fmtNum(stats.avg_output_tokens, 0)}
                          </dd>
                        </dl>
                      </article>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <Activity className="h-4 w-4 text-cyan-400" />
            <h2 className="text-sm font-semibold text-white">
              LLM Call Traces ({traces.length})
            </h2>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <select
              aria-label="Filter traces by source"
              value={sourceFilter}
              onChange={(e) => void handleFilterChange(e.target.value, providerFilter)}
              className="rounded-lg border border-slate-700 bg-[#0b1019] px-2.5 py-1 text-xs text-slate-200"
            >
              <option value="">All sources</option>
              <option value="agent">agent</option>
              <option value="playground">playground</option>
              <option value="eval">eval</option>
            </select>
            <select
              aria-label="Filter traces by provider"
              value={providerFilter}
              onChange={(e) => void handleFilterChange(sourceFilter, e.target.value)}
              className="rounded-lg border border-slate-700 bg-[#0b1019] px-2.5 py-1 text-xs text-slate-200"
            >
              <option value="">All providers</option>
              {PROVIDERS.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={!projectId}
              onClick={() => void handleFilterChange(sourceFilter, providerFilter)}
              className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
            >
              <RefreshCw className="h-3 w-3" /> Refresh
            </button>
          </div>
        </div>

        {loading ? (
          <p className="text-xs text-slate-500">Loading traces...</p>
        ) : traces.length === 0 ? (
          <p className="text-xs text-slate-500">
            No LLM call traces recorded yet for the selected filters.
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 text-[11px] text-slate-400">
                <tr>
                  <th className="py-2 pr-3 font-medium">Time</th>
                  <th className="py-2 pr-3 font-medium">Source / Role</th>
                  <th className="py-2 pr-3 font-medium">Provider / Model</th>
                  <th className="py-2 pr-3 font-medium">Attempt</th>
                  <th className="py-2 pr-3 font-medium">Latency</th>
                  <th className="py-2 pr-3 font-medium">Tokens (in/out)</th>
                  <th className="py-2 pr-3 font-medium">Tool / JSON</th>
                  <th className="py-2 font-medium">Status / Error</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {traces.map((t) => (
                  <tr key={t.id} className="align-top text-[11px] text-slate-300">
                    <td className="whitespace-nowrap py-2 pr-3 text-slate-500">
                      {new Date(t.created_at).toLocaleTimeString()}
                    </td>
                    <td className="py-2 pr-3">
                      <span className="rounded border border-slate-700 bg-[#0b1019] px-1.5 py-0.5 font-mono text-[10px]">
                        {t.source}
                      </span>
                      {t.agent_role && (
                        <span className="ml-1.5 text-slate-400">{t.agent_role}</span>
                      )}
                    </td>
                    <td className="py-2 pr-3 font-mono">
                      <span className="uppercase text-cyan-300">{t.provider}</span>/{t.model}
                      {t.fallback_from && (
                        <span className="block text-[10px] text-amber-300">
                          fallback from {t.fallback_from}
                        </span>
                      )}
                    </td>
                    <td className="py-2 pr-3 font-mono">{t.attempt}</td>
                    <td className="py-2 pr-3 font-mono">
                      {t.latency_ms !== null ? `${t.latency_ms} ms` : "N/A"}
                    </td>
                    <td className="py-2 pr-3 font-mono">
                      {t.input_tokens ?? "N/A"} / {t.output_tokens ?? "N/A"}
                    </td>
                    <td className="py-2 pr-3 font-mono">
                      {fmtFlag(t.tool_call_ok)} / {fmtFlag(t.structured_output_ok)}
                    </td>
                    <td className="py-2">
                      {t.error_type ? (
                        <span className="text-red-300">
                          <strong>{t.error_type}:</strong> {t.safe_error_summary ?? ""}
                        </span>
                      ) : (
                        <span className="text-emerald-300">ok</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}

export default function AgentsPage() {
  return (
    <AuthGuard>
      <AgentsContent />
    </AuthGuard>
  );
}
