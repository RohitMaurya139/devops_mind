import type { Metadata } from "next";
import Link from "next/link";
import {
  Activity,
  BookOpen,
  Bot,
  FlaskConical,
  LayoutDashboard,
  Plug,
  Settings,
  ShieldAlert,
} from "lucide-react";
import "./globals.css";

export const metadata: Metadata = {
  title: "DevOpsMind — Multi-LLM Incident Investigation",
  description:
    "Agentic AI-powered DevOps incident investigation platform backed by Gemini, Groq, and NVIDIA NIM.",
};

const navItems = [
  { href: "/dashboard", label: "Dashboard", icon: LayoutDashboard },
  { href: "/incidents", label: "Incidents", icon: ShieldAlert },
  { href: "/knowledge-base", label: "Knowledge Base", icon: BookOpen },
  { href: "/agents", label: "Agents & Traces", icon: Bot },
  { href: "/model-playground", label: "Model Playground", icon: FlaskConical },
  { href: "/integrations", label: "Integrations", icon: Plug },
  { href: "/settings", label: "Settings", icon: Settings },
];

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#090d14] text-slate-100 antialiased">
        <div className="flex min-h-screen">
          <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-800/80 bg-[#0d131d] md:flex">
            <div className="flex items-center gap-2.5 border-b border-slate-800/80 px-5 py-4">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-cyan-500/15 text-cyan-400">
                <Activity className="h-4 w-4" />
              </div>
              <div>
                <Link href="/" className="text-sm font-semibold tracking-tight text-white">
                  DevOpsMind
                </Link>
                <p className="text-[11px] text-slate-400">Multi-LLM SRE Assistant</p>
              </div>
            </div>

            <nav className="flex-1 space-y-1 p-3" aria-label="Primary navigation">
              {navItems.map(({ href, label, icon: Icon }) => (
                <Link
                  key={href}
                  href={href}
                  className="flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm text-slate-300 transition hover:bg-slate-800/70 hover:text-white"
                >
                  <Icon className="h-4 w-4 text-slate-400" />
                  <span>{label}</span>
                </Link>
              ))}
            </nav>

            <div className="border-t border-slate-800/80 p-4 text-xs text-slate-400">
              <p className="font-medium text-slate-300">Phase 1 Foundation</p>
              <p className="mt-1">Read-only assistant · Free-tier APIs · No Ollama required</p>
            </div>
          </aside>

          <div className="flex min-w-0 flex-1 flex-col">
            <header className="flex items-center justify-between border-b border-slate-800/80 bg-[#0b1019]/90 px-6 py-3 backdrop-blur">
              <div className="flex items-center gap-2">
                <span className="text-xs font-medium uppercase tracking-wider text-slate-400">
                  Workspace
                </span>
                <span className="text-slate-600">/</span>
                <span className="text-xs font-medium text-slate-200">DevOpsMind</span>
              </div>
              <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-1 text-xs font-medium text-cyan-300">
                Multi-LLM API Mode (Phase 1)
              </span>
            </header>

            <main className="mx-auto w-full max-w-6xl flex-1 p-6">{children}</main>
          </div>
        </div>
      </body>
    </html>
  );
}
