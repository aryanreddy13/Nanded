import { useEffect, useState } from "react";
import { api, type RootCauseRow } from "../../api/client";
import { RecBadge } from "../../components/Badge";

export function RootCauses() {
  const [rows, setRows] = useState<RootCauseRow[]>([]);
  const [brief, setBrief] = useState<{ id: string; text: string } | null>(null);

  useEffect(() => {
    api.rootCauses().then(setRows).catch(() => {});
  }, []);

  async function loadBrief(id: string) {
    try {
      const b = await api.rootCauseBrief(id);
      setBrief({ id, text: b.brief });
    } catch {
      setBrief(null);
    }
  }

  return (
    <div className="rounded border bg-white p-3 text-sm">
      <div className="mb-2 flex items-center gap-2">
        <h2 className="font-semibold">Root-Cause Graph</h2>
        <RecBadge text="recommendation" />
      </div>
      {rows.length === 0 ? (
        <p className="text-xs text-slate-500">No recurring asset clusters yet.</p>
      ) : (
        <ul className="space-y-1.5">
          {rows.slice(0, 6).map((r) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded border p-2 text-xs">
              <div>
                <strong>{r.asset_or_location}</strong> · score {r.fcaw.score.toFixed(2)} ({r.fcaw.tier}) ·{" "}
                {r.distinct_citizens} citizens · {r.case_ids.length} cases
              </div>
              <button type="button" onClick={() => void loadBrief(r.id)}
                className="rounded border bg-slate-50 px-2 py-0.5 hover:bg-slate-100">
                Permanent-fix brief
              </button>
            </li>
          ))}
        </ul>
      )}
      {brief && (
        <pre className="mt-2 whitespace-pre-wrap rounded border bg-slate-50 p-2 text-xs">{brief.text}</pre>
      )}
    </div>
  );
}
