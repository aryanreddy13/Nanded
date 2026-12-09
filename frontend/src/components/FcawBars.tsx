export interface FcawResult {
  function: string; score: number; tier: string; label: string; contributions: Record<string, number>;
  policy_overrides?: string[]; withheld_signals?: number;
}

const TIER: Record<string, string> = {
  Critical: "bg-red-600 text-white", High: "bg-orange-500 text-white", Medium: "bg-amber-300", Low: "bg-emerald-200",
};

export function FcawBars({ title, result }: { title: string; result: FcawResult | null | undefined }) {
  if (!result) return null;
  const rows = Object.entries(result.contributions).sort((a, b) => b[1] - a[1]);
  const max = Math.max(0.0001, ...rows.map(([, v]) => v));
  return (
    <div className="mt-2 rounded border p-2 text-xs">
      <div className="mb-1 flex items-center gap-2">
        <strong>{title}</strong>
        <span>{result.score.toFixed(2)}</span>
        <span className={`rounded px-1 ${TIER[result.tier] ?? TIER.Low}`}>{result.tier}</span>
        <span className="rounded bg-indigo-100 px-1">{result.label === "recommendation" ? "Recommendation" : result.label}</span>
      </div>
      {(result.policy_overrides ?? []).map((o) => <div key={o} className="mb-1 text-red-700">{o}</div>)}
      {rows.map(([name, v]) => (
        <div key={name} data-testid="fcaw-row" data-signal={name} className="flex items-center gap-2">
          <span className="w-44 truncate">{name.replace(/_/g, " ")}</span>
          <span className="h-2 rounded bg-slate-600" style={{ width: `${(v / max) * 120}px` }} />
          <span>{v.toFixed(2)}</span>
        </div>
      ))}
      {!!result.withheld_signals && (
        <div className="mt-1 text-slate-500">{result.withheld_signals} internal signal withheld (scrutiny level only)</div>
      )}
    </div>
  );
}
