import { useState } from "react";
import { ApiError, api, type GrievanceDetail, type WhyCardData } from "../../api/client";
import { WhyCard } from "./WhyCard";

export function Track() {
  const [id, setId] = useState("");
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [why, setWhy] = useState<WhyCardData | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function go() {
    setError(null); setG(null); setWhy(null);
    try {
      const detail = await api.grievance(id.trim());
      setG(detail);
      api.why(id.trim()).then(setWhy).catch(() => {});
    } catch (e) { setError(e instanceof ApiError ? e.message : "network error"); }
  }
  return (
    <div className="mx-auto max-w-2xl p-4">
      <h2 className="mb-3 text-lg font-bold text-indigo-950">Track a complaint</h2>
      <div className="flex gap-2 rounded-xl border border-stone-200 bg-white p-2 shadow-sm">
        <input className="flex-1 rounded-lg border border-stone-200 p-2 text-sm focus:border-indigo-500 focus:outline-none" value={id} onChange={(e) => setId(e.target.value)} placeholder="NS-000001" />
        <button className="rounded-lg bg-indigo-900 px-4 text-sm font-semibold text-white hover:bg-indigo-800 disabled:bg-slate-300" onClick={go} disabled={!id.trim()}>Track</button>
      </div>
      {g && (
        <div className="mt-4 rounded-xl border border-stone-200 border-t-4 border-t-indigo-900 bg-white p-4 text-sm shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 pb-2">
            <strong className="text-base text-indigo-950">{g.grievance_id}</strong>
            <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
              {g.status} · due {new Date(g.due_at).toLocaleDateString()}
            </span>
          </div>
          <ol className="mt-3 space-y-3 border-l-2 border-indigo-200 pl-4">
            {g.history.map((h, i) => (
              <li key={i} className="relative">
                <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-amber-500" />
                <div className="font-medium text-indigo-950">{h.to} <span className="text-xs font-normal text-slate-500">({h.actor})</span></div>
                {h.note && <div className="text-xs text-slate-600">{h.note}</div>}
              </li>
            ))}
          </ol>
          {why && <WhyCard data={why} />}
        </div>
      )}
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  );
}
