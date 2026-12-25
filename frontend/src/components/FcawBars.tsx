import { Icon } from "./Icon";

export interface FcawResult {
  function: string; score: number; tier: string; label: string; contributions: Record<string, number>;
  policy_overrides?: string[]; withheld_signals?: number;
}

const words = (s: string) => s.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase()).replace(/^Sla\b/, "SLA");

/** A high score is bad news for risk and priority, but good news for confidence. */
const isWarning = (r: FcawResult) => !/confidence/.test(r.function) && (r.tier === "Critical" || r.tier === "High");

export function FcawBars({ title, result }: { title: string; result: FcawResult | null | undefined }) {
  if (!result) return null;
  const rows = Object.entries(result.contributions).sort((a, b) => b[1] - a[1]);
  const max = Math.max(0.0001, ...rows.map(([, v]) => v));
  return (
    <details className="group border-t border-line py-3" open={(result.policy_overrides ?? []).length > 0 || undefined}>
      <summary className="flex cursor-pointer flex-wrap items-baseline gap-x-2 text-sm">
        <strong className="font-semibold">{title}</strong>
        <span>{result.score.toFixed(2)}</span>
        <span className={isWarning(result) ? "font-semibold text-red-600" : "text-soft"}>{result.tier}</span>
        <span className="ml-auto text-xs text-soft">{result.label === "recommendation" ? "Recommendation" : result.label}</span>
        <span aria-hidden="true" className="self-center text-soft transition-transform duration-200 group-open:rotate-45"><Icon name="plus" size={18} /></span>
      </summary>
      <div className="mt-2 space-y-1.5 text-xs">
        {(result.policy_overrides ?? []).map((o) => <div key={o} className="font-medium text-red-600">{o}</div>)}
        {rows.map(([name, v]) => (
          <div key={name} data-testid="fcaw-row" data-signal={name} className="grid grid-cols-[minmax(7rem,11rem)_1fr_2.5rem] items-center gap-3">
            <span>{words(name)}</span>
            <span className="h-2 rounded-r bg-road" style={{ width: `${Math.max(1, (v / max) * 100)}%` }} />
            <span className="text-right">{v.toFixed(2)}</span>
          </div>
        ))}
        {!!result.withheld_signals && (
          <div className="text-soft">{result.withheld_signals} internal signal withheld (scrutiny level only)</div>
        )}
      </div>
    </details>
  );
}
