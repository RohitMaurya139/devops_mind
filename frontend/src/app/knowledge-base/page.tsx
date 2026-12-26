"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AlertCircle, BookOpen, RefreshCw, Search, Trash2, Upload } from "lucide-react";
import { AuthGuard } from "@/components/AuthGuard";
import {
  deleteKnowledgeDocument,
  listKnowledgeDocuments,
  listProjects,
  pasteKnowledgeDocument,
  reindexKnowledgeProject,
  searchKnowledgeBase,
  uploadKnowledgeDocument,
  type DocumentSourceType,
  type KnowledgeDocumentResponse,
  type KnowledgeSearchResponse,
  type ProjectResponse,
} from "@/lib/api/client";

function KnowledgeBaseContent() {
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [projectId, setProjectId] = useState("");
  const [docs, setDocs] = useState<KnowledgeDocumentResponse[]>([]);
  const [sourceType, setSourceType] = useState<DocumentSourceType>("runbook");
  const [service, setService] = useState("");
  const [pasteName, setPasteName] = useState("runbook-note.md");
  const [pasteContent, setPasteContent] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [searchSourceFilter, setSearchSourceFilter] = useState<DocumentSourceType | "">("");
  const [searchResult, setSearchResult] = useState<KnowledgeSearchResponse | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);

  const loadDocs = useCallback(async (pid: string) => {
    if (!pid) return;
    setLoading(true);
    setError(null);
    try {
      setDocs(await listKnowledgeDocuments(pid));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load documents.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void listProjects()
      .then((list) => {
        setProjects(list);
        if (list.length > 0) {
          setProjectId(list[0].id);
          void loadDocs(list[0].id);
        } else {
          setLoading(false);
        }
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : "Failed to load projects.");
        setLoading(false);
      });
  }, [loadDocs]);

  async function handleUpload(file: File | undefined) {
    if (!file || !projectId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await uploadKnowledgeDocument({
        project_id: projectId,
        source_type: sourceType,
        service,
        file,
      });
      setNotice(
        res.embedding_note ??
          `Ingested '${res.filename}' (${res.chunks_created} chunks, embedded=${String(res.embedded)}).`,
      );
      await loadDocs(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handlePaste(event: FormEvent) {
    event.preventDefault();
    if (!projectId || !pasteContent.trim()) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await pasteKnowledgeDocument({
        project_id: projectId,
        filename: pasteName.trim() || "note.md",
        source_type: sourceType,
        service: service.trim() || undefined,
        content: pasteContent,
      });
      setPasteContent("");
      setNotice(
        res.embedding_note ??
          `Ingested '${res.filename}' (${res.chunks_created} chunks, embedded=${String(res.embedded)}).`,
      );
      await loadDocs(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Ingest failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleReindex() {
    if (!projectId) return;
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      const res = await reindexKnowledgeProject(projectId);
      setNotice(
        `Re-indexed ${res.documents_reindexed} document(s) / ${res.chunks_reindexed} chunk(s) ` +
          `into index v${res.index_version} (${res.provider}:${res.model}, ${res.dimensions}d).`,
      );
      await loadDocs(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Re-index failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleDelete(docId: string) {
    setBusy(true);
    setError(null);
    try {
      await deleteKnowledgeDocument(docId);
      await loadDocs(projectId);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Delete failed.");
    } finally {
      setBusy(false);
    }
  }

  async function handleSearch(event: FormEvent) {
    event.preventDefault();
    if (!projectId || !searchQuery.trim()) return;
    setBusy(true);
    setError(null);
    try {
      const res = await searchKnowledgeBase({
        project_id: projectId,
        query: searchQuery.trim(),
        top_k: 5,
        source_type: searchSourceFilter || undefined,
      });
      setSearchResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight text-white">Knowledge Base</h1>
          <p className="mt-1 text-sm text-slate-400">
            Ingest runbooks, deployment diffs, past incidents, and logs for Hybrid RAG search
            (pgvector cosine + Postgres FTS + RRF).
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            aria-label="Select project"
            value={projectId}
            onChange={(e) => {
              setProjectId(e.target.value);
              void loadDocs(e.target.value);
            }}
            className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
          <button
            type="button"
            disabled={busy || !projectId}
            onClick={() => void handleReindex()}
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-3 py-2 text-xs font-medium text-cyan-300 hover:bg-cyan-500/20 disabled:opacity-50"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${busy ? "animate-spin" : ""}`} />
            Re-index Vectors
          </button>
        </div>
      </div>

      {notice && (
        <div className="rounded-lg border border-cyan-500/30 bg-cyan-500/10 p-3 text-xs text-cyan-200">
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
        <h2 className="text-sm font-semibold text-white">Hybrid RAG Search</h2>
        <form onSubmit={(e) => void handleSearch(e)} className="mt-3 flex flex-wrap gap-2">
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="e.g. MongooseServerSelectionError pool exhausted"
            className="min-w-[240px] flex-1 rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <select
            aria-label="Filter source type"
            value={searchSourceFilter}
            onChange={(e) => setSearchSourceFilter(e.target.value as DocumentSourceType | "")}
            className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
          >
            <option value="">All types</option>
            <option value="runbook">Runbook</option>
            <option value="deployment_diff">Deployment Diff</option>
            <option value="past_incident">Past Incident</option>
            <option value="log">Log</option>
            <option value="doc">Doc</option>
          </select>
          <button
            type="submit"
            disabled={busy || !searchQuery.trim()}
            className="inline-flex items-center gap-1.5 rounded-lg bg-cyan-500 px-4 py-2 text-xs font-medium text-slate-950 hover:bg-cyan-400 disabled:opacity-50"
          >
            <Search className="h-3.5 w-3.5" /> Search
          </button>
        </form>

        {searchResult && (
          <div className="mt-4 space-y-3">
            <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
              <span>
                Mode:{" "}
                <strong className="rounded bg-slate-800 px-1.5 py-0.5 text-cyan-300">
                  {searchResult.retrieval_mode}
                </strong>
              </span>
              {searchResult.note && <span className="text-amber-300">{searchResult.note}</span>}
            </div>
            {!searchResult.found_relevant ? (
              <p className="text-xs text-slate-500">No relevant evidence found for this query.</p>
            ) : (
              <ul className="space-y-3">
                {searchResult.results.map((item) => (
                  <li
                    key={item.chunk_id}
                    className="rounded-lg border border-slate-800 bg-[#0b1019] p-4 text-xs"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-cyan-300">{item.citation_label}</span>
                      <span className="text-[11px] text-slate-400">
                        {item.source_type}
                        {item.section ? ` · ${item.section}` : ""} · RRF {item.score.toFixed(4)}
                      </span>
                    </div>
                    <pre className="mt-2 whitespace-pre-wrap font-mono text-[11px] text-slate-300">
                      {item.excerpt}
                    </pre>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="text-sm font-semibold text-white">Ingest Document</h2>
          <label className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700">
            <Upload className="h-3.5 w-3.5" />
            Upload .md / .txt / .log / .pdf
            <input
              type="file"
              accept=".md,.markdown,.txt,.log,.pdf"
              className="hidden"
              disabled={busy}
              onChange={(e) => void handleUpload(e.target.files?.[0])}
            />
          </label>
        </div>

        <form onSubmit={(e) => void handlePaste(e)} className="mt-4 space-y-3">
          <div className="grid gap-3 sm:grid-cols-3">
            <input
              type="text"
              value={pasteName}
              onChange={(e) => setPasteName(e.target.value)}
              placeholder="runbook.md"
              aria-label="Document filename"
              className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
            />
            <select
              aria-label="Source type"
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value as DocumentSourceType)}
              className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
            >
              <option value="runbook">Runbook</option>
              <option value="deployment_diff">Deployment Diff</option>
              <option value="past_incident">Past Incident</option>
              <option value="log">Log</option>
              <option value="doc">Doc</option>
            </select>
            <input
              type="text"
              value={service}
              onChange={(e) => setService(e.target.value)}
              placeholder="service tag (optional)"
              aria-label="Service tag"
              className="rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-xs text-slate-200 focus:border-cyan-500 focus:outline-none"
            />
          </div>
          <textarea
            rows={4}
            value={pasteContent}
            onChange={(e) => setPasteContent(e.target.value)}
            placeholder="Paste Markdown runbook, diff summary, or post-mortem (secrets redacted on ingest)..."
            className="w-full rounded-lg border border-slate-700 bg-[#0b1019] p-3 font-mono text-xs text-slate-200 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={busy || !pasteContent.trim()}
            className="rounded-lg bg-slate-800 px-4 py-2 text-xs font-medium text-slate-100 hover:bg-slate-700 disabled:opacity-50"
          >
            Ingest Pasted Document
          </button>
        </form>
      </section>

      <section className="rounded-xl border border-slate-800 bg-[#0f1622] p-6">
        <h2 className="text-sm font-semibold text-white">Documents ({docs.length})</h2>
        {loading ? (
          <p className="mt-3 text-xs text-slate-400">Loading documents...</p>
        ) : docs.length === 0 ? (
          <p className="mt-3 text-xs text-slate-500">No documents ingested in this project yet.</p>
        ) : (
          <ul className="mt-4 divide-y divide-slate-800">
            {docs.map((doc) => (
              <li key={doc.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div className="flex items-center gap-2.5">
                  <BookOpen className="h-4 w-4 text-slate-400" />
                  <div>
                    <div className="flex items-center gap-2">
                      <p className="text-sm font-medium text-slate-100">{doc.filename}</p>
                      {Boolean(doc.metadata_json.simulated) && (
                        <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] text-amber-300">
                          Simulated
                        </span>
                      )}
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] ${
                          doc.metadata_json.indexed
                            ? "bg-emerald-500/15 text-emerald-300"
                            : "bg-slate-800 text-slate-400"
                        }`}
                      >
                        {doc.metadata_json.indexed ? "Indexed" : "Not indexed"}
                      </span>
                    </div>
                    <p className="text-xs text-slate-500">
                      {doc.source_type} · {doc.chunk_count} chunk{doc.chunk_count === 1 ? "" : "s"}
                    </p>
                  </div>
                </div>
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => void handleDelete(doc.id)}
                  className="rounded-lg border border-red-500/30 p-1.5 text-red-300 hover:bg-red-500/15"
                  aria-label={`Delete ${doc.filename}`}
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

export default function KnowledgeBasePage() {
  return (
    <AuthGuard>
      <KnowledgeBaseContent />
    </AuthGuard>
  );
}
