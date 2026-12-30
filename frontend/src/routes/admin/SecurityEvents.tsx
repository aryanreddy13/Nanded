import { useEffect, useState } from "react";
import { ApiError, api, type SecurityEventRow } from "../../api/client";

export function SecurityEvents({ onOpen, version }: { onOpen: (id: string) => void; version: number }) {
  const [rows, setRows] = useState<SecurityEventRow[]>([]);
  const [gidFilter, setGidFilter] = useState("");
  const [catFilter, setCatFilter] = useState("");
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setErr(null);
    api.securityEvents({
      grievance_id: gidFilter.trim() || undefined,
      category: catFilter || undefined,
    }).then(setRows).catch((e) => setErr(e instanceof ApiError ? e.message : "Could not load security events"));
  }, [gidFilter, catFilter, version]);

  const categories = Array.from(new Set(rows.map((r) => r.category))).sort();

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 className="text-xl font-bold">Security events &amp; prompt-injection audit</h2>
          <p className="text-sm text-soft">Distinguishes suspicious-content warnings from blocked unauthorised actions. User content is data, never authority.</p>
        </div>
        <div className="flex flex-wrap gap-2 text-xs">
          <input
            type="search"
            value={gidFilter}
            onChange={(e) => setGidFilter(e.target.value)}
            placeholder="Filter grievance ID…"
            className="rounded-lg border border-line bg-white px-2.5 py-1.5"
          />
          <select
            aria-label="Filter category"
            value={catFilter}
            onChange={(e) => setCatFilter(e.target.value)}
            className="rounded-lg border border-line bg-white px-2 py-1.5"
          >
            <option value="">All categories</option>
            {categories.map((c) => <option key={c} value={c}>{c}</option>)}
          </select>
        </div>
      </div>
      {err && <p role="alert" className="rounded-lg border border-red-300 bg-red-50 px-3 py-2 text-sm text-red-800">{err}</p>}
      <div className="overflow-x-auto rounded-xl border border-line bg-white">
        <table className="w-full text-left text-xs">
          <thead className="border-b border-line bg-stone-50 text-soft">
            <tr>
              <th className="p-2.5">Kind</th>
              <th className="p-2.5">Category / Source</th>
              <th className="p-2.5">Grievance</th>
              <th className="p-2.5">Outcome</th>
              <th className="p-2.5">Reason</th>
              <th className="p-2.5">Workflow continued</th>
            </tr>
          </thead>
          <tbody>
            {rows.length === 0 ? (
              <tr><td colSpan={6} className="p-4 text-center text-soft">No security events recorded.</td></tr>
            ) : rows.map((r) => (
              <tr key={r.id} className="border-t border-line/60">
                <td className="p-2.5 font-semibold">{r.event_kind}</td>
                <td className="p-2.5">{r.category} <span className="text-soft">({r.source})</span></td>
                <td className="p-2.5">
                  {r.grievance_id ? (
                    <button type="button" className="font-mono text-road underline" onClick={() => onOpen(r.grievance_id!)}>
                      {r.grievance_id}
                    </button>
                  ) : "—"}
                </td>
                <td className="p-2.5">
                  <span className={`rounded-full px-2 py-0.5 font-medium ${r.blocked ? "bg-red-100 text-red-800" : "bg-amber-100 text-amber-900"}`}>
                    {r.blocked ? "BLOCKED" : "WARNING"}
                  </span>
                </td>
                <td className="p-2.5">{r.reason}</td>
                <td className="p-2.5">{r.processing_continued ? "Yes" : "No"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
