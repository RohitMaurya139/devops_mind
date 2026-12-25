"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, CheckCircle2, Clock, RefreshCw } from "lucide-react";
import { fetchBackendHealth, type HealthResponse } from "@/lib/api/client";

export default function HomePage() {
  const [loading, setLoading] = useState(true);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function loadHealth() {
    setLoading(true);
    setError(null);
    const result = await fetchBackendHealth();
    if (result.ok && result.data) {
      setHealth(result.data);
    } else {
      setHealth(null);
      setError(result.error ?? "Backend unreachable");
    }
    setLoading(false);
  }

  useEffect(() => {
    void loadHealth();
  }, []);

  return (
    <div className="space-y-6">
      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <h1 className="text-2xl font-semibold tracking-tight text-white">DevOpsMind</h1>
            <p className="mt-1.5 max-w-2xl text-sm text-slate-400">
              Multi-LLM Agentic AI incident investigation platform powered by Google Gemini, Groq,
              and NVIDIA NIM free-tier APIs with PostgreSQL + pgvector hybrid RAG and human-in-the-loop
              safety controls.
            </p>
          </div>
          <button
            type="button"
            onClick={() => void loadHealth()}
            className="inline-flex items-center gap-2 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh Status
          </button>
        </div>
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <div className="mb-4 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-white">Backend Connectivity</h2>
          {loading ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-slate-400">
              <Clock className="h-3.5 w-3.5" /> Checking...
            </span>
          ) : health ? (
            <span className="inline-flex items-center gap-1.5 text-xs text-emerald-400">
              <CheckCircle2 className="h-3.5 w-3.5" /> Reachable (v{health.version})
            </span>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-xs text-amber-400">
              <AlertCircle className="h-3.5 w-3.5" /> Not reachable
            </span>
          )}
        </div>

        {error && (
          <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 p-3 text-xs text-amber-200">
            Could not reach FastAPI backend ({error}). Start it with{" "}
            <code className="rounded bg-black/30 px-1 py-0.5">
              cd backend &amp;&amp; uv run uvicorn app.main:app --reload --port 8000
            </code>
            .
          </div>
        )}

        {health && (
          <div className="space-y-4">
            <div className="grid gap-3 sm:grid-cols-3">
              {Object.entries(health.llm_providers).map(([provider, info]) => (
                <div
                  key={provider}
                  className="rounded-lg border border-slate-800 bg-[#0b1019] p-4"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-sm font-medium capitalize text-white">{provider}</span>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${
                        info.configured
                          ? "bg-cyan-500/15 text-cyan-300"
                          : "bg-slate-800 text-slate-400"
                      }`}
                    >
                      {info.configured ? "Key configured" : "No key"}
                    </span>
                  </div>
                  <p className="mt-2 text-xs text-slate-400">
                    Connectivity: <span className="text-slate-300">{info.connectivity_status}</span>
                  </p>
                </div>
              ))}
            </div>

            <div className="flex flex-wrap gap-4 text-xs text-slate-400">
              <span>
                Default provider:{" "}
                <strong className="capitalize text-slate-200">{health.default_llm_provider}</strong>
              </span>
              <span>
                Database: <strong className="text-slate-200">{health.database_status}</strong>
              </span>
              <span>
                Embeddings:{" "}
                <strong className="text-slate-200">
                  {health.embeddings.provider} / {health.embeddings.model} (
                  {health.embeddings.dimensions}d)
                </strong>
              </span>
            </div>
          </div>
        )}
      </section>

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
        {[
          {
            href: "/incidents",
            title: "Incidents",
            desc: "Create incidents, upload logs, run deterministic parsing and LangGraph investigations (Phase 2 & 6).",
          },
          {
            href: "/model-playground",
            title: "Model Playground",
            desc: "Compare Gemini, Groq, and NVIDIA NIM side by side on prompts and sample DevOps incidents (Phase 8).",
          },
          {
            href: "/settings",
            title: "LLM Provider Settings",
            desc: "Select per-agent models, fallback order, and run live connectivity probes (Phase 3 & 8).",
          },
        ].map((card) => (
          <Link
            key={card.href}
            href={card.href}
            className="rounded-xl border border-slate-800 bg-[#0f1622] p-5 transition hover:border-cyan-500/40"
          >
            <h3 className="text-sm font-semibold text-white">{card.title}</h3>
            <p className="mt-1.5 text-xs leading-relaxed text-slate-400">{card.desc}</p>
          </Link>
        ))}
      </section>
    </div>
  );
}
