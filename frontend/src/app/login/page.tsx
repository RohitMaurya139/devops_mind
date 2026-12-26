"use client";

import { useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { AlertCircle, Terminal } from "lucide-react";
import { useAuth } from "@/components/AuthProvider";
import { getAuthMode, loginLocalDev, loginUser } from "@/lib/api/client";

export default function LoginPage() {
  const router = useRouter();
  const { setSession } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [localDevEnabled, setLocalDevEnabled] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [devSubmitting, setDevSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    void getAuthMode()
      .then((res) => setLocalDevEnabled(res.local_dev_auth_mode))
      .catch(() => setLocalDevEnabled(false));
  }, []);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError(null);
    setSubmitting(true);
    try {
      const session = await loginUser({ email: email.trim(), password });
      setSession(session);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign in failed.");
    } finally {
      setSubmitting(false);
    }
  }

  async function handleLocalDev() {
    setError(null);
    setDevSubmitting(true);
    try {
      const session = await loginLocalDev();
      setSession(session);
      router.push("/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Local dev sign-in unavailable.");
    } finally {
      setDevSubmitting(false);
    }
  }

  return (
    <div className="mx-auto max-w-md rounded-xl border border-slate-800 bg-[#0f1622] p-7">
      <h1 className="text-xl font-semibold text-white">Sign in to DevOpsMind</h1>
      <p className="mt-1 text-sm text-slate-400">
        Access your scoped projects, incidents, uploaded logs, and parsed evidence.
      </p>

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
        <div>
          <label htmlFor="email" className="block text-xs font-medium text-slate-300">
            Email
          </label>
          <input
            id="email"
            type="email"
            required
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            placeholder="you@example.com"
            className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 placeholder-slate-500 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <div>
          <label htmlFor="password" className="block text-xs font-medium text-slate-300">
            Password
          </label>
          <input
            id="password"
            type="password"
            required
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            className="mt-1 w-full rounded-lg border border-slate-700 bg-[#0b1019] px-3 py-2 text-sm text-slate-100 focus:border-cyan-500 focus:outline-none"
          />
        </div>

        <button
          type="submit"
          disabled={submitting}
          className="w-full rounded-lg bg-cyan-500 px-4 py-2 text-sm font-medium text-slate-950 transition hover:bg-cyan-400 disabled:opacity-60"
        >
          {submitting ? "Signing in..." : "Sign in"}
        </button>
      </form>

      {localDevEnabled && (
        <div className="mt-5 rounded-lg border border-amber-500/30 bg-amber-500/5 p-4">
          <p className="text-xs font-medium text-amber-300">Local Development Mode</p>
          <p className="mt-1 text-[11px] text-slate-400">
            Signs in as <code className="text-slate-300">local-dev@devopsmind.local</code> (enabled
            only in development/test). Includes seeded synthetic <code className="text-slate-300">[DEMO]</code> incidents.
          </p>
          <button
            type="button"
            disabled={devSubmitting}
            onClick={() => void handleLocalDev()}
            className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-2 text-xs font-medium text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-60"
          >
            <Terminal className="h-3.5 w-3.5" />
            {devSubmitting ? "Signing in..." : "Continue as Local Dev Account"}
          </button>
        </div>
      )}

      <p className="mt-5 text-center text-xs text-slate-400">
        Need an account?{" "}
        <Link href="/register" className="text-cyan-400 hover:underline">
          Register
        </Link>
      </p>
    </div>
  );
}
