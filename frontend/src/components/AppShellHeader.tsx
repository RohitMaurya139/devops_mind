"use client";

import Link from "next/link";
import { LogOut, UserCircle2 } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";

export function AppShellHeader() {
  const { user, loading, logout } = useAuth();

  return (
    <header className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800/80 bg-[#0b1019]/90 px-6 py-3 backdrop-blur">
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
          Workspace
        </span>
        <span className="text-slate-600">/</span>
        <span className="text-xs font-medium text-slate-200">DevOpsMind</span>
        <span className="ml-2 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 text-[11px] font-medium text-cyan-300">
          Phase 2 MVP
        </span>
      </div>

      <div className="flex items-center gap-3">
        {loading ? (
          <span className="text-xs text-slate-500">Checking auth...</span>
        ) : user ? (
          <>
            <div className="flex items-center gap-2 text-xs text-slate-300">
              <UserCircle2 className="h-4 w-4 text-cyan-400" />
              <span className="max-w-[180px] truncate">{user.email}</span>
              {user.is_local_dev && (
                <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                  Local Dev
                </span>
              )}
            </div>
            <button
              type="button"
              onClick={logout}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/70 px-2.5 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
            >
              <LogOut className="h-3.5 w-3.5" />
              Sign out
            </button>
          </>
        ) : (
          <div className="flex items-center gap-2">
            <Link
              href="/login"
              className="rounded-lg border border-slate-700 bg-slate-800/70 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-700"
            >
              Sign in
            </Link>
            <Link
              href="/register"
              className="rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-medium text-slate-950 transition hover:bg-cyan-400"
            >
              Register
            </Link>
          </div>
        )}
      </div>
    </header>
  );
}
