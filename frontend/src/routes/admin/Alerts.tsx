import { useEffect, useState } from "react";
import { ApiError, api, type AlertRow } from "../../api/client";

const TIER: Record<string, string> = {
  Critical: "bg-red-600 text-white", High: "bg-orange-500 text-white", Medium: "bg-amber-300", Low: "bg-slate-200",
};

export function Alerts() {
  const [rows, setRows] = useState<AlertRow[]>([]);
  const [msg, setMsg] = useState<string | null>(null);
  const load = () => api.alerts().then(setRows).catch(() => setRows([]));
  useEffect(() => { load(); }, []);
  async function ack(id: number) {
    try { await api.ackAlert(id); setMsg(`alert ${id} acknowledged`); load(); }
    catch (e) { setMsg(e instanceof ApiError ? e.message : "network error"); }
  }
  return (
    <section>
      <h2 className="mb-2 font-semibold">Alerts (watchdog, escalations, pattern alerts)</h2>
      {msg && <p className="mb-2 text-sm">{msg}</p>}
      <ul className="space-y-2">
        {rows.map((a) => (
          <li key={a.id} className={`rounded-lg border p-2.5 text-sm ${a.kind === "emergency" ? "border-red-400 bg-red-50" : "bg-white"}`}>
            <span className={`mr-2 rounded px-1.5 py-0.5 text-xs font-semibold ${TIER[a.tier] ?? TIER.Low}`}>{a.tier}</span>
            <span className="mr-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs uppercase">{a.kind}</span>
            {a.kind === "emergency" && (
              <span className="mr-2 rounded bg-red-600 px-1.5 py-0.5 text-xs font-bold text-white">108/112</span>
            )}
            {a.message}
            <div className="mt-1">
              {a.acknowledged_by
                ? <span className="text-xs text-slate-500">acknowledged by {a.acknowledged_by}</span>
                : <button className="rounded border px-2" onClick={() => ack(a.id)}>Acknowledge</button>}
            </div>
          </li>
        ))}
        {rows.length === 0 && <li className="text-sm text-slate-500">No alerts.</li>}
      </ul>
    </section>
  );
}
