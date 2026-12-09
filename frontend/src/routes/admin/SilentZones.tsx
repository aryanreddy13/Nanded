import { useEffect, useState } from "react";
import { api, type SilentZoneRow } from "../../api/client";

export function SilentZones() {
  const [rows, setRows] = useState<SilentZoneRow[]>([]);

  useEffect(() => {
    api.silentZones().then(setRows).catch(() => {});
  }, []);

  const flagged = rows.filter((r) => r.flagged);
  return (
    <div className="rounded border bg-white p-3 text-sm">
      <h2 className="mb-2 font-semibold">Silent Zone Radar</h2>
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500">Loading taluka baselines…</p>
      ) : flagged.length === 0 ? (
        <p className="text-xs text-slate-600">No silent zones flagged ({rows.length} talukas within expected range).</p>
      ) : (
        <ul className="space-y-1 text-xs">
          {flagged.map((r) => (
            <li key={r.taluka} className="flex items-center justify-between rounded border border-amber-300 bg-amber-50 p-2">
              <span><strong>{r.taluka}</strong>: {r.observed} observed vs {r.expected} expected (ratio {r.ratio})</span>
              <span className="text-slate-600">gap {r.response_gap_days >= 0 ? "+" : ""}{r.response_gap_days}d</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
