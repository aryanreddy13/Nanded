import { useEffect, useState } from "react";
import { ApiError, api, type AlertRow, type CadencePolicy, type CadenceTier } from "../../api/client";

const TIER: Record<string, string> = {
  Critical: "bg-red-600 text-white", High: "bg-orange-500 text-white", Medium: "bg-amber-300", Low: "bg-slate-200",
};

function describeCadence(t: CadenceTier): string {
  const chans = (t.channels ?? ["email"]).map((c) => c.toUpperCase()).join(" + ");
  const sup = t.supervisor_sms ? " + Supervisor SMS" : "";
  if (t.every_minutes) {
    const hrs = t.working_hours_only ? " (working hrs)" : " (24x7 until ack)";
    return `${chans}${sup} · every ${t.every_minutes} min${hrs}`;
  }
  if (t.times_per_day) return `${chans}${sup} · ${t.times_per_day}x / day`;
  if (t.digest) return `${chans}${sup} · ${t.digest} digest`;
  return `${chans}${sup}`;
}

export function Alerts() {
  const [rows, setRows] = useState<AlertRow[]>([]);
  const [cadence, setCadence] = useState<CadencePolicy | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const load = () => {
    api.alerts().then(setRows).catch(() => setRows([]));
    api.alertsCadence().then(setCadence).catch(() => setCadence(null));
  };
  useEffect(() => { load(); }, []);
  async function ack(id: number) {
    try { await api.ackAlert(id); setMsg(`alert ${id} acknowledged`); load(); }
    catch (e) { setMsg(e instanceof ApiError ? e.message : "network error"); }
  }
  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-semibold text-indigo-950">Alerts (watchdog, escalations, pattern alerts)</h2>
        <span className="rounded bg-emerald-100 px-2 py-0.5 text-[11px] font-semibold text-emerald-900">
          All mock channels / n8n test webhooks ({cadence?.policy ?? "RULE-9"})
        </span>
      </div>
      {cadence && cadence.tiers.length > 0 && (
        <div className="grid grid-cols-1 gap-2 rounded-xl border border-stone-200 bg-white p-3 shadow-sm sm:grid-cols-2 lg:grid-cols-4">
          {cadence.tiers.map((t) => (
            <div key={t.tier} className="rounded-lg border border-stone-100 bg-stone-50 p-2 text-xs">
              <div className="flex items-center justify-between">
                <span className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${TIER[t.tier] ?? TIER.Low}`}>{t.tier}</span>
                <span className="text-[10px] text-slate-500">mock outbox</span>
              </div>
              <div className="mt-1 font-medium text-slate-700">{describeCadence(t)}</div>
            </div>
          ))}
        </div>
      )}
      {msg && <p className="mb-2 text-sm">{msg}</p>}
      <ul className="space-y-2">
        {rows.map((a) => (
          <li key={a.id} className={`rounded-lg border p-2.5 text-sm ${a.kind === "emergency" ? "border-red-400 bg-red-50" : "bg-white"}`}>
            <span className={`mr-2 rounded px-1.5 py-0.5 text-xs font-semibold ${TIER[a.tier] ?? TIER.Low}`}>{a.tier}</span>
            <span className="mr-2 rounded bg-slate-100 px-1.5 py-0.5 text-xs uppercase">{a.kind}</span>
            {a.checkpoint && <span className="mr-2 rounded bg-indigo-50 px-1.5 py-0.5 text-xs text-indigo-900">{a.checkpoint}</span>}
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
