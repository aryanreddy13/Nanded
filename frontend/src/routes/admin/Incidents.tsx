import { useEffect, useState } from "react";
import { api, type IncidentRow } from "../../api/client";

export function Incidents({ onOpen }: { onOpen?: (id: string) => void }) {
  const [rows, setRows] = useState<IncidentRow[]>([]);
  useEffect(() => { api.incidents().then(setRows).catch(() => setRows([])); }, []);
  return (
    <section className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <h2 className="mb-2 font-bold text-indigo-950">Incidents (human-confirmed; each grievance keeps its own record)</h2>
      <ul className="space-y-2">
        {rows.map((i) => (
          <li key={i.incident_id} className="rounded-lg border border-stone-200 bg-stone-50/50 p-3 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <strong className="font-mono text-indigo-950">{i.incident_id}</strong>
              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900">
                {i.distinct_citizens} distinct citizens
              </span>
              <span className="text-xs text-slate-600">{i.departments.join(", ")}</span>
            </div>
            <div className="mt-2 flex flex-wrap gap-2 text-xs">
              {i.grievance_ids.map((g) => (
                <button
                  key={g}
                  type="button"
                  onClick={() => onOpen?.(g)}
                  className="rounded border border-stone-300 bg-white px-2 py-0.5 font-mono font-semibold text-indigo-800 underline hover:bg-indigo-50"
                >
                  {g} ({i.statuses[g] ?? "?"})
                </button>
              ))}
            </div>
          </li>
        ))}
        {rows.length === 0 && <li className="text-sm text-slate-500">No incidents yet.</li>}
      </ul>
    </section>
  );
}
