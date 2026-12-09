import { useEffect, useState } from "react";
import { api, type IncidentRow } from "../../api/client";

export function Incidents() {
  const [rows, setRows] = useState<IncidentRow[]>([]);
  useEffect(() => { api.incidents().then(setRows).catch(() => setRows([])); }, []);
  return (
    <section>
      <h2 className="mb-2 font-semibold">Incidents (human-confirmed; each grievance keeps its own record)</h2>
      <ul className="space-y-2">
        {rows.map((i) => (
          <li key={i.incident_id} className="rounded border bg-white p-2 text-sm">
            <strong>{i.incident_id}</strong>
            <span className="ml-2 text-xs text-slate-600">{i.distinct_citizens} distinct citizens · {i.departments.join(", ")}</span>
            <div className="mt-1 text-xs">
              {i.grievance_ids.map((g) => `${g} (${i.statuses[g] ?? "?"})`).join(" · ")}
            </div>
          </li>
        ))}
        {rows.length === 0 && <li className="text-sm text-slate-500">No incidents yet.</li>}
      </ul>
    </section>
  );
}
