"use client";

import { useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, Plus, RefreshCw } from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import { useAuth } from "@/components/AuthProvider";
import {
  listIncidents,
  listProjects,
  type IncidentResponse,
  type IncidentSeverity,
  type ProjectResponse,
} from "@/lib/api/client";

const SEVERITY_ORDER: IncidentSeverity[] = ["critical", "high", "medium", "low"];
const SEVERITY_BAR: Record<IncidentSeverity, string> = {
  critical: "bg-red-500",
  high: "bg-orange-400",
  medium: "bg-amber-400",
  low: "bg-sky-400",
};

function DashboardContent() {
  const { user } = useAuth();
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [incidents, setIncidents] = useState<IncidentResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      const [projData, incData] = await Promise.all([
        listProjects(),
        listIncidents({ limit: 100 }),
      ]);
      setProjects(projData);
      setIncidents(incData.items);
      setTotal(incData.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load dashboard data.");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  const activeCount = incidents.filter((i) => !["resolved", "closed", "cancelled"].includes(i.status)).length;
  const resolvedCount = incidents.filter((i) => ["resolved", "closed"].includes(i.status)).length;
  const highSeverityCount = incidents.filter((i) =>
    ["high", "critical"].includes(i.severity),
  ).length;
  const severityCounts = SEVERITY_ORDER.reduce<Record<IncidentSeverity, number>>(
    (acc, sev) => {
      acc[sev] = incidents.filter((i) => i.severity === sev).length;
      return acc;
    },
    { critical: 0, high: 0, medium: 0, low: 0 },
  );
  const hasDemoItems = incidents.some((i) => i.title.includes("[DEMO]"));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Dashboard</h1>
          <p className="mt-1 text-sm text-slate-400">
            Live database counts for {user?.email}. Zero simulated telemetry metrics are shown.
          </p>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void load()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/80 px-3 py-2 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
            Refresh
          </button>
          <Link
            href="/incidents/new"
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-2 text-xs font-medium text-slate-950 transition hover:bg-cyan-400"
          >
            <Plus className="h-3.5 w-3.5" />
            New Incident
          </Link>
        </div>
      </div>

      {hasDemoItems && (
        <div className="rounded-lg border border-amber-500/30 bg-amber-500/10 px-4 py-2.5 text-xs text-amber-200">
          Items tagged <strong>[DEMO]</strong> are synthetic sample incidents seeded from{" "}
          <code className="rounded bg-black/30 px-1">sample_data/</code>.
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

      <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[
          { label: "Total Incidents", value: loading ? "—" : total },
          { label: "Active Incidents", value: loading ? "—" : activeCount },
          { label: "Resolved / Closed", value: loading ? "—" : resolvedCount },
          { label: "High / Critical", value: loading ? "—" : highSeverityCount },
        ].map((card) => (
          <div key={card.label} className="rounded-xl border border-slate-800 bg-[#0f1622] p-5">
            <p className="text-xs font-medium text-slate-400">{card.label}</p>
            <p className="mt-2 text-3xl font-semibold text-white">{card.value}</p>
          </div>
        ))}
      </section>

      <section className="grid gap-6 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-5">
          <h2 className="text-sm font-semibold text-white">Severity Distribution</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            Based on {incidents.length} loaded incident{incidents.length === 1 ? "" : "s"}
          </p>
          <div className="mt-4 space-y-3">
            {SEVERITY_ORDER.map((sev) => {
              const count = severityCounts[sev];
              const pct = incidents.length > 0 ? Math.round((count / incidents.length) * 100) : 0;
              return (
                <div key={sev}>
                  <div className="flex items-center justify-between text-xs">
                    <span className="capitalize text-slate-300">{sev}</span>
                    <span className="text-slate-400">
                      {count} ({pct}%)
                    </span>
                  </div>
                  <div className="mt-1 h-2 w-full overflow-hidden rounded-full bg-slate-800">
                    <div
                      className={`h-full rounded-full ${SEVERITY_BAR[sev]}`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
          <div className="mt-5 border-t border-slate-800 pt-3 text-xs text-slate-400">
            Projects: <strong className="text-slate-200">{loading ? "—" : projects.length}</strong>
          </div>
        </div>

        <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-5 lg:col-span-2">
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">Recent Incidents</h2>
            <Link href="/incidents" className="text-xs text-cyan-400 hover:underline">
              View all
            </Link>
          </div>

          {loading ? (
            <p className="mt-4 text-xs text-slate-400">Loading incidents...</p>
          ) : incidents.length === 0 ? (
            <div className="mt-6 rounded-lg border border-dashed border-slate-700 p-6 text-center">
              <p className="text-sm text-slate-300">No incidents yet.</p>
              <p className="mt-1 text-xs text-slate-500">
                Create your first incident and attach logs to run deterministic parsing.
              </p>
              <Link
                href="/incidents/new"
                className="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-medium text-slate-950 hover:bg-cyan-400"
              >
                <Plus className="h-3.5 w-3.5" /> Create Incident
              </Link>
            </div>
          ) : (
            <ul className="mt-4 divide-y divide-slate-800">
              {incidents.slice(0, 6).map((inc) => (
                <li key={inc.id} className="py-3">
                  <Link
                    href={`/incidents/${inc.id}`}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg p-1.5 transition hover:bg-slate-800/50"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-medium text-slate-100">{inc.title}</p>
                      <p className="mt-0.5 text-xs text-slate-400">
                        {inc.service} · {inc.environment}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 text-[11px]">
                      <span className="rounded-full border border-slate-700 bg-slate-800 px-2 py-0.5 capitalize text-slate-300">
                        {inc.severity}
                      </span>
                      <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 capitalize text-cyan-300">
                        {inc.status.replaceAll("_", " ")}
                      </span>
                    </div>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </div>
  );
}

export default function DashboardPage() {
  return (
    <AuthGuard>
      <DashboardContent />
    </AuthGuard>
  );
}
