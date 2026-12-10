import { useEffect, useState } from "react";
import { api, type FcawCaseDetail, type FcawOverview, type QueueRow } from "../../api/client";
import { RecBadge } from "../../components/Badge";

const PALETTE = ["#312e81", "#d97706", "#0284c7", "#059669", "#7c3aed", "#dc2626"];

const TIER_STYLE: Record<string, string> = {
  Critical: "bg-red-600 text-white",
  High: "bg-orange-500 text-white",
  Medium: "bg-amber-300 text-indigo-950",
  Low: "bg-emerald-200 text-emerald-950",
};

export function DecisionCore({ cases }: { cases?: QueueRow[] }) {
  const [overview, setOverview] = useState<FcawOverview | null>(null);
  const [mode, setMode] = useState<"illustrative" | "calibrated">("illustrative");
  const [queue, setQueue] = useState<QueueRow[]>(cases ?? []);
  const [selectedId, setSelectedId] = useState<string>("");
  const [detail, setDetail] = useState<FcawCaseDetail | null>(null);
  const [hovered, setHovered] = useState<{ fn: string; sig: string; pct: number } | null>(null);

  useEffect(() => {
    api.fcawOverview().then(setOverview).catch(() => {});
  }, []);

  useEffect(() => {
    if (cases && cases.length > 0) {
      setQueue(cases);
      if (!selectedId) setSelectedId(cases[0].grievance_id);
      return;
    }
    api.queue().then((rows) => {
      setQueue(rows);
      if (!selectedId && rows.length > 0) setSelectedId(rows[0].grievance_id);
    }).catch(() => {});
  }, [cases, selectedId]);

  useEffect(() => {
    if (!selectedId) return;
    api.fcawCase(selectedId, mode).then(setDetail).catch(() => setDetail(null));
  }, [selectedId, mode]);

  if (!overview) {
    return (
      <div className="rounded-xl border border-stone-200 bg-white p-4 text-xs text-slate-500 shadow-sm">
        Loading FCAW Decision Core…
      </div>
    );
  }

  const weightsMap = overview[mode];
  const otherMap = mode === "illustrative" ? overview.calibrated : overview.illustrative;

  return (
    <div className="space-y-3 text-xs">
      {/* Header + formula + illustrative/calibrated toggle */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-stone-200 border-l-4 border-l-indigo-900 bg-white px-4 py-3 shadow-sm">
        <div>
          <div className="flex items-center gap-2">
            <h2 className="text-base font-bold text-indigo-950">FCAW Decision Core</h2>
            <RecBadge text={overview.label} />
          </div>
          <div className="mt-1 flex flex-wrap items-center gap-3 text-slate-700">
            <code className="rounded bg-indigo-50 px-2 py-0.5 font-mono text-[12px] font-semibold text-indigo-950">
              S_f = ∑(w_&#123;f,i&#125; · x_i), ∑w = 1
            </code>
            <span>
              Tiers: Medium ≥ {overview.tiers.medium} · High ≥ {overview.tiers.high} · Critical ≥ {overview.tiers.critical}
            </span>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <div className="flex rounded-lg bg-stone-100 p-0.5 font-semibold" role="group" aria-label="Weight profile">
            {(["illustrative", "calibrated"] as const).map((m) => (
              <button
                key={m}
                type="button"
                aria-pressed={mode === m}
                onClick={() => setMode(m)}
                className={`rounded-md px-3 py-1 capitalize transition ${
                  mode === m ? "bg-indigo-950 text-white shadow-sm" : "text-slate-600 hover:text-indigo-950"
                }`}
              >
                {m}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Main 1080p single-screen 2-column grid */}
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-12">
        {/* Left: 6 Stacked Weight Bars + Calibration Metrics */}
        <div className="space-y-3 lg:col-span-6">
          <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
            <div className="mb-2 flex items-center justify-between">
              <h3 className="font-bold text-indigo-950">
                6-Function Signal Weights ({mode})
              </h3>
              <span className="text-[11px] text-slate-500">100% stacked split per function</span>
            </div>
            <div className="space-y-2.5">
              {overview.functions.map((fn) => {
                const w = weightsMap[fn] ?? {};
                const ow = otherMap[fn] ?? {};
                const entries = Object.entries(w);
                const changed = entries.some(([k, v]) => Math.abs(v - (ow[k] ?? v)) > 0.005);
                return (
                  <div key={fn} className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-slate-800">{fn}</span>
                      <div className="flex items-center gap-2">
                        {hovered?.fn === fn && (
                          <span className="rounded bg-indigo-950 px-1.5 py-0.5 text-[10px] font-semibold text-white">
                            {hovered.sig}: {hovered.pct.toFixed(1)}%
                          </span>
                        )}
                        <span className="text-[11px] text-slate-500">
                          {changed ? (mode === "calibrated" ? "calibrated Δ" : "has calibrated fit") : "prior kept"}
                        </span>
                      </div>
                    </div>
                    <div className="flex h-5 w-full overflow-hidden rounded-md border border-stone-200" aria-label={`${fn} weight bar`}>
                      {entries.map(([sig, val], idx) => {
                        const pct = Math.round(val * 1000) / 10;
                        return (
                          <div
                            key={sig}
                            data-testid={`seg-${fn}-${sig}`}
                            onMouseEnter={() => setHovered({ fn, sig, pct })}
                            onMouseLeave={() => setHovered((h) => (h?.fn === fn && h?.sig === sig ? null : h))}
                            title={`${sig}: ${pct.toFixed(1)}% (other: ${( (ow[sig] ?? val) * 100 ).toFixed(1)}%)`}
                            style={{ width: `${pct}%`, background: PALETTE[idx % PALETTE.length] }}
                            className="flex cursor-pointer items-center justify-center overflow-hidden px-1 text-[10px] font-semibold text-white transition-opacity hover:opacity-90"
                          >
                            {pct >= 12 ? `${pct.toFixed(0)}%` : ""}
                          </div>
                        );
                      })}
                    </div>
                    <div className="flex flex-wrap gap-x-2.5 gap-y-0.5 text-[10.5px] text-slate-600">
                      {entries.map(([sig, val], idx) => (
                        <span key={sig} className="flex items-center gap-1">
                          <span className="inline-block h-2 w-2 rounded-sm" style={{ background: PALETTE[idx % PALETTE.length] }} />
                          {sig} <strong>{(val * 100).toFixed(1)}%</strong>
                          {changed && (
                            <span className="text-slate-400">({((ow[sig] ?? val) * 100).toFixed(1)}%)</span>
                          )}
                        </span>
                      ))}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
            <div className="mb-2 flex items-center justify-between">
              <h3 className="font-bold text-indigo-950">Held-Out Calibration Metrics (docs/metrics)</h3>
              {overview.auditor_calibration && (
                <span className="text-[11px] text-slate-500">
                  Auditor conformal: {overview.auditor_calibration.n_correct} ok / {overview.auditor_calibration.n_wrong} wrong
                </span>
              )}
            </div>
            <table className="w-full text-left text-[11px]">
              <thead className="border-b border-stone-200 text-slate-500">
                <tr>
                  <th className="py-1">Function</th>
                  <th>Train/Test</th>
                  <th>AUC before → after</th>
                  <th>Brier before → after</th>
                  <th>Guard</th>
                </tr>
              </thead>
              <tbody>
                {overview.calibration_metrics.map((m) => (
                  <tr key={m.function} className="border-b border-stone-100 last:border-0">
                    <td className="py-1 font-semibold text-slate-800">{m.function}</td>
                    <td>{m.train_test}</td>
                    <td>{m.auc_before.toFixed(3)} → {m.auc_after.toFixed(3)}</td>
                    <td>{m.brier_before.toFixed(3)} → {m.brier_after.toFixed(3)}</td>
                    <td>
                      <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase ${
                        m.status === "adopted" ? "bg-emerald-100 text-emerald-800" : "bg-amber-100 text-amber-800"
                      }`}>
                        {m.status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Right: Case Picker -> Shared Signal Cache + Per-Function Contributions */}
        <div className="space-y-3 lg:col-span-6">
          <div className="rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
            <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
              <label className="flex items-center gap-2 font-bold text-indigo-950">
                <span>Inspect Case</span>
                <select
                  aria-label="Inspect Case"
                  value={selectedId}
                  onChange={(e) => setSelectedId(e.target.value)}
                  className="rounded-lg border border-stone-300 bg-white px-2 py-1 text-xs font-normal text-slate-800"
                >
                  {queue.map((q) => (
                    <option key={q.grievance_id} value={q.grievance_id}>
                      {q.grievance_id} · {q.status} · {q.priority} ({q.taluka ?? ""})
                    </option>
                  ))}
                </select>
              </label>
              <RecBadge text={detail?.label ?? "recommendation"} />
            </div>

            {detail ? (
              <div className="space-y-3">
                <div>
                  <div className="mb-1 flex items-center justify-between text-[11px] font-semibold text-slate-600">
                    <span>Shared Signal Cache (x_i)</span>
                    {detail.withheld_signals > 0 && (
                      <span className="text-slate-400">{detail.withheld_signals} internal signal withheld</span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {Object.entries(detail.signals_cache).map(([sig, val]) => (
                      <span key={sig} className="rounded border border-indigo-200 bg-indigo-50 px-2 py-0.5 text-[11px] text-indigo-950">
                        {sig}: <strong>{val.toFixed(2)}</strong>
                      </span>
                    ))}
                    {detail.missing_signals.map((sig) => (
                      <span
                        key={sig}
                        title="No evidence yet — dropped and remaining weights renormalised"
                        className="rounded border border-stone-200 bg-stone-100 px-2 py-0.5 text-[11px] text-slate-400"
                      >
                        {sig}: missing (dropped)
                      </span>
                    ))}
                  </div>
                </div>

                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {overview.functions.map((fn) => {
                    const res = detail.functions[fn];
                    if (!res) return null;
                    const contribs = Object.entries(res.contributions);
                    return (
                      <div key={fn} className="rounded-lg border border-stone-200 bg-stone-50/50 p-2">
                        <div className="mb-1 flex flex-wrap items-center justify-between gap-1">
                          <span className="font-bold text-indigo-950">{fn}</span>
                          <div className="flex flex-wrap items-center gap-1">
                            {res.score !== null && res.tier ? (
                              <>
                                <span className="font-mono font-bold">{res.score.toFixed(2)}</span>
                                <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${TIER_STYLE[res.tier] ?? TIER_STYLE.Low}`}>
                                  {res.tier}
                                </span>
                              </>
                            ) : (
                              <span className="rounded bg-stone-200 px-1.5 py-0.5 text-[10px] text-slate-600">no evidence</span>
                            )}
                            <RecBadge text={res.label} />
                          </div>
                        </div>
                        <div className="space-y-0.5 text-[10.5px]">
                          {contribs.map(([sig, cval]) => (
                            <div key={sig} className="flex items-center justify-between text-slate-700">
                              <span className="truncate">{sig} ({((res.weights[sig] ?? 0) * 100).toFixed(0)}%)</span>
                              <span className="font-mono">+{cval.toFixed(3)}</span>
                            </div>
                          ))}
                          {res.dropped_signals.map((sig) => (
                            <div key={sig} className="flex items-center justify-between text-slate-400 line-through">
                              <span className="truncate">{sig}</span>
                              <span>dropped</span>
                            </div>
                          ))}
                          {res.dropped_signals.length > 0 && (
                            <div className="pt-0.5 text-[10px] italic text-slate-500">
                              {res.score !== null
                                ? "Missing signals dropped; remaining weights renormalised."
                                : res.explanation}
                            </div>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            ) : (
              <p className="text-slate-500">Select a case to inspect its shared signal cache.</p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
