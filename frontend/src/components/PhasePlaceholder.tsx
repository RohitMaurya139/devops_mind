export function PhasePlaceholder({
  title,
  phase,
  description,
}: {
  title: string;
  phase: string;
  description: string;
}) {
  return (
    <div className="rounded-xl border border-slate-800 bg-[#0f1622] p-8">
      <span className="inline-block rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 text-xs font-medium text-cyan-300">
        {phase}
      </span>
      <h1 className="mt-3 text-xl font-semibold text-white">{title}</h1>
      <p className="mt-2 max-w-2xl text-sm text-slate-400">{description}</p>
      <p className="mt-4 text-xs text-slate-500">
        No simulated live metrics are displayed on this placeholder page. Full implementation is
        tracked in <code className="text-slate-300">IMPLEMENTATION_PLAN.md</code>.
      </p>
    </div>
  );
}
