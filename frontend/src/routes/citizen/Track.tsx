import { useState } from "react";
import { ApiError, api, type GrievanceDetail, type WhyCardData } from "../../api/client";
import { WhyCard } from "./WhyCard";

export function Track() {
  const [id, setId] = useState("");
  const [phone, setPhone] = useState("");
  const [reason, setReason] = useState("");
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [why, setWhy] = useState<WhyCardData | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function go() {
    setError(null); setMsg(null); setG(null); setWhy(null);
    try {
      const detail = await api.grievance(id.trim());
      setG(detail);
      api.why(id.trim()).then(setWhy).catch(() => {});
    } catch (e) { setError(e instanceof ApiError ? e.message : "network error"); }
  }

  async function confirmFix() {
    if (!g) return;
    setError(null); setMsg(null);
    try {
      const r = await api.confirmResolution(g.grievance_id, { phone: phone.trim() || undefined });
      await go();
      setMsg(`Confirmed: ${r.status}`);
    } catch (e) { setError(e instanceof ApiError ? e.message : "confirm failed"); }
  }

  async function disputeFix() {
    if (!g) return;
    setError(null); setMsg(null);
    try {
      const r = await api.disputeResolution(g.grievance_id, {
        phone: phone.trim() || undefined,
        reason: reason.trim() || "Issue not resolved",
      });
      await go();
      setMsg(`Disputed: ${r.status}`);
    } catch (e) { setError(e instanceof ApiError ? e.message : "dispute failed"); }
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
            <div className="flex flex-wrap items-center gap-2">
              <strong className="text-base text-indigo-950">{g.grievance_id}</strong>
              {g.officer_id && <span className="rounded bg-stone-100 px-2 py-0.5 text-xs text-slate-700">Officer {g.officer_id}</span>}
              {g.priority && <span className="rounded bg-indigo-100 px-2 py-0.5 text-xs font-semibold text-indigo-950">Priority {g.priority}</span>}
            </div>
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
          {(g.status === "PROVISIONALLY_CLOSED" || g.pending_closure_review) && (
            <div className="mt-3 space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs">
              <p className="font-semibold text-indigo-950">
                {g.status === "PROVISIONALLY_CLOSED"
                  ? "Is it fixed? Confirm resolution or dispute to reopen automatically."
                  : "Is it fixed? Closure verification is pending senior review — you may dispute to reopen."}
              </p>
              <div className="flex flex-wrap gap-2">
                <input className="rounded border bg-white px-2 py-1" placeholder="Phone (if provided)" value={phone} onChange={(e) => setPhone(e.target.value)} />
                <input className="flex-1 rounded border bg-white px-2 py-1" placeholder="Dispute reason (optional)" value={reason} onChange={(e) => setReason(e.target.value)} />
              </div>
              <div className="flex gap-2">
                {g.status === "PROVISIONALLY_CLOSED" && (
                  <button type="button" onClick={() => void confirmFix()} className="rounded bg-emerald-700 px-3 py-1 font-semibold text-white">Confirm resolved</button>
                )}
                <button type="button" onClick={() => void disputeFix()} className="rounded bg-red-700 px-3 py-1 font-semibold text-white">Dispute / Reopen</button>
              </div>
            </div>
          )}
          {msg && <p className="mt-2 text-xs font-semibold text-emerald-700">{msg}</p>}
          {why && <WhyCard data={why} />}
        </div>
      )}
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  );
}
