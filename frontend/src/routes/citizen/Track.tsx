import { useState } from "react";
import { ApiError, api, type GrievanceDetail } from "../../api/client";

export function Track() {
  const [id, setId] = useState("");
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function go() {
    setError(null); setG(null);
    try { setG(await api.grievance(id.trim())); } catch (e) { setError(e instanceof ApiError ? e.message : "network error"); }
  }
  return (
    <div className="mx-auto max-w-2xl p-4">
      <h2 className="mb-2 font-semibold">Track a complaint</h2>
      <div className="flex gap-2">
        <input className="rounded border p-2" value={id} onChange={(e) => setId(e.target.value)} placeholder="NS-000001" />
        <button className="rounded bg-sky-700 px-4 text-white" onClick={go} disabled={!id.trim()}>Track</button>
      </div>
      {g && (
        <div className="mt-3 rounded border bg-white p-3 text-sm">
          <p><strong>{g.grievance_id}</strong>: {g.status}, due {new Date(g.due_at).toLocaleDateString()}</p>
          <ol className="mt-2 list-decimal pl-5">{g.history.map((h, i) => <li key={i}>{h.to} ({h.actor}) {h.note}</li>)}</ol>
        </div>
      )}
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  );
}
