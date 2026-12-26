"use client";

import { useEffect, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  Play,
  Plus,
  Sparkles,
  Trash2,
  XCircle,
} from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import {
  comparePlaygroundModels,
  getLLMModels,
  getLLMProviders,
  getPlaygroundSampleIncident,
  listProjects,
  type LLMModelInfo,
  type LLMProviderStatus,
  type PlaygroundCompareResponse,
  type PlaygroundMode,
  type PlaygroundTarget,
} from "@/lib/api/client";

const PROVIDERS: Array<"gemini" | "groq" | "nvidia"> = ["gemini", "groq", "nvidia"];

function formatTokens(val: number | null): string {
  return val === null ? "N/A" : val.toLocaleString();
}

function formatBool(val: boolean | null): string {
  if (val === null) return "N/A";
  return val ? "Pass" : "Fail";
}

function ModelPlaygroundContent() {
  const [providers, setProviders] = useState<LLMProviderStatus[]>([]);
  const [models, setModels] = useState<LLMModelInfo[]>([]);
  const [projectId, setProjectId] = useState<string | undefined>(undefined);
  const [targets, setTargets] = useState<PlaygroundTarget[]>([]);
  const [prompt, setPrompt] = useState("");
  const [mode, setMode] = useState<PlaygroundMode>("text");
  const [temperature, setTemperature] = useState(0.1);
  const [response, setResponse] = useState<PlaygroundCompareResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [running, setRunning] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    async function loadCatalog() {
      try {
        const [provRows, modelRows, projectRows] = await Promise.all([
          getLLMProviders(),
          getLLMModels(),
          listProjects(),
        ]);
        if (!active) return;
        setProviders(provRows);
        setModels(modelRows);
        setProjectId(projectRows[0]?.id);
        const initial: PlaygroundTarget[] = provRows
          .filter((p): p is LLMProviderStatus & { provider: "gemini" | "groq" | "nvidia" } =>
            PROVIDERS.includes(p.provider as "gemini" | "groq" | "nvidia"),
          )
          .slice(0, 3)
          .map((p) => ({ provider: p.provider, model: p.default_model }));
        setTargets(initial);
      } catch (err) {
        if (active) setError(err instanceof Error ? err.message : "Could not load LLM catalog.");
      } finally {
        if (active) setLoading(false);
      }
    }
    void loadCatalog();
    return () => {
      active = false;
    };
  }, []);

  function modelsFor(provider: string): LLMModelInfo[] {
    return models.filter((m) => m.provider === provider);
  }

  function providerConfigured(provider: string): boolean {
    return providers.find((p) => p.provider === provider)?.configured ?? false;
  }

  function updateTargetProvider(index: number, provider: "gemini" | "groq" | "nvidia") {
    const defaultModel =
      providers.find((p) => p.provider === provider)?.default_model ??
      modelsFor(provider)[0]?.model ??
      "";
    setTargets((prev) =>
      prev.map((t, i) => (i === index ? { provider, model: defaultModel } : t)),
    );
  }

  function updateTargetModel(index: number, model: string) {
    setTargets((prev) => prev.map((t, i) => (i === index ? { ...t, model } : t)));
  }

  function addTarget() {
    if (targets.length >= 4) return;
    const fallbackProv = PROVIDERS[targets.length % PROVIDERS.length];
    const defaultModel =
      providers.find((p) => p.provider === fallbackProv)?.default_model ??
      modelsFor(fallbackProv)[0]?.model ??
      "";
    setTargets((prev) => [...prev, { provider: fallbackProv, model: defaultModel }]);
  }

  function removeTarget(index: number) {
    if (targets.length <= 1) return;
    setTargets((prev) => prev.filter((_, i) => i !== index));
  }

  async function handleLoadSample() {
    setError(null);
    try {
      const sample = await getPlaygroundSampleIncident();
      setPrompt(sample.prompt);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load sample incident.");
    }
  }

  async function handleCompare() {
    if (!prompt.trim() || targets.length === 0) return;
    setRunning(true);
    setError(null);
    try {
      const res = await comparePlaygroundModels({
        project_id: projectId,
        prompt: prompt.trim(),
        mode,
        temperature,
        targets,
      });
      setResponse(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Model comparison failed.");
    } finally {
      setRunning(false);
    }
  }

  return (
    <div className="space-y-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <FlaskConical className="h-5 w-5 text-cyan-400" />
            <h1 className="text-xl font-semibold text-white">Model Playground</h1>
          </div>
          <p className="mt-1 text-sm text-slate-400">
            Compare Google Gemini, Groq, and NVIDIA NIM side by side with honest latency, nullable
            token counts, structured-output, and tool-calling checks.
          </p>
        </div>
        <button
          type="button"
          onClick={() => void handleLoadSample()}
          className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-1.5 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20"
        >
          <Sparkles className="h-3.5 w-3.5" /> Load Sample Incident
        </button>
      </header>

      <div className="flex items-start gap-2 rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
        <span>
          <strong>Free-tier privacy warning:</strong> Never submit confidential production logs,
          PII, or real credentials. DevOpsMind redacts detected secrets automatically before calling
          external APIs.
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

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6 space-y-5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold text-white">
            Models to Compare ({targets.length}/4)
          </h2>
          <button
            type="button"
            disabled={targets.length >= 4 || loading}
            onClick={addTarget}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700 disabled:opacity-50"
          >
            <Plus className="h-3.5 w-3.5" /> Add Model
          </button>
        </div>

        {loading ? (
          <p className="text-xs text-slate-500">Loading provider catalog...</p>
        ) : (
          <div className="grid gap-3 md:grid-cols-2 lg:grid-cols-4">
            {targets.map((target, idx) => {
              const configured = providerConfigured(target.provider);
              const provModels = modelsFor(target.provider);
              return (
                <div
                  key={`${target.provider}-${idx}`}
                  className="rounded-lg border border-slate-800 bg-[#0b1019] p-3 space-y-2"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span
                      className={`rounded border px-1.5 py-0.5 text-[10px] font-medium ${
                        configured
                          ? "border-emerald-500/40 bg-emerald-500/10 text-emerald-300"
                          : "border-slate-700 bg-slate-800/70 text-slate-400"
                      }`}
                    >
                      {configured ? "Key set" : "No key"}
                    </span>
                    {targets.length > 1 && (
                      <button
                        type="button"
                        onClick={() => removeTarget(idx)}
                        aria-label={`Remove model slot ${idx + 1}`}
                        className="text-slate-500 hover:text-red-300"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </div>
                  <select
                    aria-label={`Provider slot ${idx + 1}`}
                    value={target.provider}
                    onChange={(e) =>
                      updateTargetProvider(
                        idx,
                        e.target.value as "gemini" | "groq" | "nvidia",
                      )
                    }
                    className="w-full rounded border border-slate-700 bg-[#090d14] px-2 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  >
                    {PROVIDERS.map((p) => (
                      <option key={p} value={p}>
                        {p.toUpperCase()}
                      </option>
                    ))}
                  </select>
                  <select
                    aria-label={`Model slot ${idx + 1}`}
                    value={target.model}
                    onChange={(e) => updateTargetModel(idx, e.target.value)}
                    className="w-full rounded border border-slate-700 bg-[#090d14] px-2 py-1.5 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
                  >
                    {provModels.map((m) => (
                      <option key={m.model} value={m.model}>
                        {m.display_name}
                      </option>
                    ))}
                    {!provModels.some((m) => m.model === target.model) && target.model && (
                      <option value={target.model}>{target.model}</option>
                    )}
                  </select>
                </div>
              );
            })}
          </div>
        )}

        <div className="grid gap-4 md:grid-cols-2">
          <div>
            <label className="text-xs font-medium text-slate-400">Evaluation Mode</label>
            <div className="mt-1.5 flex flex-wrap gap-2">
              {(
                [
                  ["text", "Text"],
                  ["structured", "Structured JSON"],
                  ["tool_calling", "Tool Calling"],
                ] as const
              ).map(([value, label]) => (
                <button
                  key={value}
                  type="button"
                  onClick={() => setMode(value)}
                  className={`rounded-lg border px-3 py-1.5 text-xs font-medium transition ${
                    mode === value
                      ? "border-cyan-500/60 bg-cyan-500/15 text-cyan-200"
                      : "border-slate-700 bg-[#0b1019] text-slate-400 hover:text-slate-200"
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          <div>
            <label
              htmlFor="playground-temp"
              className="flex items-center justify-between text-xs font-medium text-slate-400"
            >
              <span>Temperature</span>
              <span className="font-mono text-slate-200">{temperature.toFixed(1)}</span>
            </label>
            <input
              id="playground-temp"
              type="range"
              min={0}
              max={1}
              step={0.1}
              value={temperature}
              onChange={(e) => setTemperature(parseFloat(e.target.value))}
              className="mt-2.5 w-full accent-cyan-400"
            />
          </div>
        </div>

        <div>
          <label htmlFor="playground-prompt" className="text-xs font-medium text-slate-400">
            Prompt or Synthetic Incident Description
          </label>
          <textarea
            id="playground-prompt"
            rows={5}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder="Describe an incident or click 'Load Sample Incident'..."
            className="mt-1.5 w-full rounded-lg border border-slate-700 bg-[#090d14] p-3 font-mono text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-[11px] text-slate-500">
            Each model is invoked directly (no silent fallback) and logged to LLM call traces.
          </p>
          <button
            type="button"
            disabled={running || !prompt.trim() || targets.length === 0}
            onClick={() => void handleCompare()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-medium text-slate-950 transition hover:bg-cyan-400 disabled:opacity-50"
          >
            <Play className="h-3.5 w-3.5" />
            {running ? "Running Comparison..." : "Run Comparison"}
          </button>
        </div>
      </section>

      {response && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <span>
              Mode: <strong className="text-slate-200">{response.mode}</strong>
              {response.prompt_redacted && (
                <span className="ml-2 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-300">
                  Secrets redacted before send
                </span>
              )}
            </span>
            <span className="text-[11px] text-slate-500">{response.note}</span>
          </div>

          <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
            {response.results.map((item, idx) => (
              <article
                key={`${item.provider}-${item.model}-${idx}`}
                className="flex flex-col rounded-xl border border-slate-800 bg-[#0f1622] p-4 text-xs"
              >
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-400">
                      {item.provider}
                    </p>
                    <p className="font-mono text-xs font-semibold text-white">{item.model}</p>
                  </div>
                  {item.status === "ok" ? (
                    <span className="inline-flex items-center gap-1 rounded border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[10px] font-medium text-emerald-300">
                      <CheckCircle2 className="h-3 w-3" /> OK
                    </span>
                  ) : (
                    <span className="inline-flex items-center gap-1 rounded border border-red-500/40 bg-red-500/10 px-2 py-0.5 text-[10px] font-medium text-red-300">
                      <XCircle className="h-3 w-3" /> {item.error_type ?? "error"}
                    </span>
                  )}
                </div>

                <dl className="mt-3 grid grid-cols-2 gap-2 rounded-lg border border-slate-800 bg-[#0b1019] p-2.5 text-[11px]">
                  <div>
                    <dt className="text-slate-500">Latency</dt>
                    <dd className="font-mono text-slate-200">
                      {item.latency_ms !== null ? `${item.latency_ms} ms` : "N/A"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Tokens (in / out)</dt>
                    <dd className="font-mono text-slate-200">
                      {formatTokens(item.input_tokens)} / {formatTokens(item.output_tokens)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Structured JSON</dt>
                    <dd className="font-mono text-slate-200">
                      {formatBool(item.structured_output_ok)}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-slate-500">Tool Call</dt>
                    <dd className="font-mono text-slate-200">{formatBool(item.tool_call_ok)}</dd>
                  </div>
                </dl>

                {item.status === "ok" ? (
                  <pre className="mt-3 max-h-80 flex-1 overflow-auto whitespace-pre-wrap rounded-lg border border-slate-800 bg-[#090d14] p-3 font-mono text-[11px] text-slate-200">
                    {item.tool_calls && item.tool_calls.length > 0
                      ? JSON.stringify(
                          { tool_calls: item.tool_calls, content: item.response_text },
                          null,
                          2,
                        )
                      : (item.response_text ?? "(empty response)")}
                  </pre>
                ) : (
                  <div className="mt-3 rounded-lg border border-red-500/20 bg-red-500/5 p-3 text-[11px] text-red-200">
                    {item.safe_error_summary ?? "Provider returned an error."}
                  </div>
                )}
              </article>
            ))}
          </div>
        </section>
      )}
    </div>
  );
}

export default function ModelPlaygroundPage() {
  return (
    <AuthGuard>
      <ModelPlaygroundContent />
    </AuthGuard>
  );
}
