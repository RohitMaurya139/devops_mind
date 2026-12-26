"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { AlertCircle, Plus, RefreshCw } from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import { listIncidents, type IncidentResponse } from "@/lib/api/client";

function IncidentsListContent() {
  const [items, setItems] = useState<IncidentResponse[]>([]);
  const [total, setTotal] = useState(0);
  const [statusFilter, setStatusFilter] = useState("");
  const [severityFilter, setSeverityFilter] = useState("");
  const [serviceFilter, setServiceFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await listIncidents({
        status: statusFilter || undefined,
        severity: severityFilter || undefined,
        service: serviceFilter.trim() || undefined,
        limit: 50,
      });
      setItems(res.items);
      setTotal(res.total);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load incidents.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, severityFilter, serviceFilter]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Incidents</h1>
          <p className="mt-1 text-sm text-slate-400">
            Showing {items.length} of {total} scoped incident{total === 1 ? "" : "s"}.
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

      <div className="grid gap-3 rounded-xl border border-slate-800 bg-[#0f1622] p-4 sm:grid-cols-3">
        <div>
          <label htmlFor="filter-status" className="block text-[11px] font-medium text-slate-400">
            Status
          </label>
          <select
            id="filter-status"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="">All statuses</option>
            <option value="open">Open</option>
            <option value="investigating">Investigating</option>
            <option value="approval_required">Approval Required</option>
            <option value="needs_user_input">Needs User Input</option>
            <option value="resolved">Resolved</option>
            <option value="closed">Closed</option>
          </select>
        </div>

        <div>
          <label htmlFor="filter-severity" className="block text-[11px] font-medium text-slate-400">
            Severity
          </label>
          <select
            id="filter-severity"
            value={severityFilter}
            onChange={(e) => setSeverityFilter(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="">All severities</option>
            <option value="critical">Critical</option>
            <option value="high">High</option>
            <option value="medium">Medium</option>
            <option value="low">Low</option>
          </select>
        </div>

        <div>
          <label htmlFor="filter-service" className="block text-[11px] font-medium text-slate-400">
            Service (exact match)
          </label>
          <input
            id="filter-service"
            type="text"
            value={serviceFilter}
            onChange={(e) => setServiceFilter(e.target.value)}
            placeholder="e.g. orders-api"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
        </div>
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

      {loading ? (
        <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-8 text-sm text-slate-400">
          Loading incidents...
        </div>
      ) : items.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-700 bg-[#0f1622] p-10 text-center">
          <p className="text-sm font-medium text-slate-200">No matching incidents found.</p>
          <p className="mt-1 text-xs text-slate-500">
            Adjust filters or create a new incident with pasted or uploaded logs.
          </p>
        </div>
      ) : (
        <div className="overflow-hidden rounded-xl border border-slate-800 bg-[#0f1622]">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-800 bg-[#0b1019] text-xs uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-4 py-3">Incident</th>
                <th className="px-4 py-3">Service</th>
                <th className="px-4 py-3">Severity</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Created</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800">
              {items.map((inc) => (
                <tr key={inc.id} className="transition hover:bg-slate-800/40">
                  <td className="px-4 py-3">
                    <Link
                      href={`/incidents/${inc.id}`}
                      className="font-medium text-slate-100 hover:text-cyan-300"
                    >
                      {inc.title}
                    </Link>
                    {inc.title.includes("[DEMO]") && (
                      <span className="ml-2 rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                        Simulated
                      </span>
                    )}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-300">
                    {inc.service}
                    <span className="block text-[11px] text-slate-500">{inc.environment}</span>
                  </td>
                  <td className="px-4 py-3 text-xs capitalize text-slate-300">{inc.severity}</td>
                  <td className="px-4 py-3 text-xs capitalize text-cyan-300">
                    {inc.status.replaceAll("_", " ")}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-400">
                    {new Date(inc.created_at).toLocaleString()}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function IncidentsPage() {
  return (
    <AuthGuard>
      <IncidentsListContent />
    </AuthGuard>
  );
}
