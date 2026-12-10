import { useEffect, useState } from "react";
import { api, type SilentZoneRow } from "../../api/client";

export function SilentZones() {
  const [rows, setRows] = useState<SilentZoneRow[]>([]);

  useEffect(() => {
    api.silentZones().then(setRows).catch(() => {});
  }, []);

  const flagged = rows.filter((r) => r.flagged);
  const active = rows.filter((r) => !r.flagged && r.observed > 0).slice(0, 6);
  return (
    <div className="space-y-3 rounded-xl border border-stone-200 bg-white p-4 text-sm shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold text-indigo-950">Silent Zone Radar</h2>
        <span className="rounded bg-amber-100 px-2 py-0.5 text-[11px] font-semibold text-amber-950">
          Historical baseline vs last 30 days
        </span>
      </div>
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500">Loading taluka baselines…</p>
      ) : flagged.length === 0 ? (
        <p className="text-xs text-slate-600">No silent zones flagged ({rows.length} talukas within expected range).</p>
      ) : (
        <ul className="space-y-2 text-xs">
          {flagged.map((r) => (
            <li key={r.taluka} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-400 bg-amber-50 p-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-amber-500 px-2 py-0.5 text-[10px] font-bold uppercase text-indigo-950">
                  Flagged for outreach
                </span>
                <span>
                  <strong className="text-sm text-indigo-950">{r.taluka}</strong>: {r.observed} observed vs {r.expected} expected (ratio {r.ratio})
                </span>
              </div>
              <span className="text-slate-700">response gap {r.response_gap_days >= 0 ? "+" : ""}{r.response_gap_days}d</span>
            </li>
          ))}
        </ul>
      )}
      {active.length > 0 && (
        <div>
          <div className="mb-1.5 text-[11px] font-semibold uppercase tracking-wide text-slate-500">
            Active neighbouring talukas (comparison)
          </div>
          <div className="grid grid-cols-2 gap-1.5 text-xs sm:grid-cols-3">
            {active.map((r) => (
              <div key={r.taluka} className="rounded border border-stone-200 bg-stone-50 px-2.5 py-1.5">
                <strong className="text-indigo-950">{r.taluka}</strong>: {r.observed} live (exp {r.expected})
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
