import { useState } from "react";
import { ApiError, api, type AlertRow } from "../../api/client";
import { useLoad } from "../../utils/useLoad";
import { CaseLink, ListState, PageHead, sentence } from "./ui";

const TIER: Record<string, string> = {
  Critical: "bg-red-600 text-white", High: "bg-orange-600 text-white", Medium: "bg-marigold text-ink", Low: "bg-line text-ink",
};

export function Alerts({ onOpen, version = 0 }: { onOpen?: (id: string) => void; version?: number }) {
  const { data, failed, reload } = useLoad<AlertRow[]>(() => api.alerts(), version);
  const [msg, setMsg] = useState<string | null>(null);
  async function ack(a: AlertRow) {
    try { await api.ackAlert(a.id); setMsg(`Acknowledged: ${a.message}`); void reload(); }
    catch (e) { setMsg(e instanceof ApiError ? e.message : "The alert was not acknowledged. Try again."); }
  }
  return (
    <section>
      <PageHead title="Alerts" note="Missed deadlines, escalations, emergencies and repeating problems." />
      {msg && <p role="status" className="mb-4 rounded-xl bg-road-tint p-4 font-medium">{msg}</p>}
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No alerts.">
        <ul className="sheet px-5">
          {(data ?? []).map((a) => (
            <li key={a.id} className="grid items-center gap-x-5 gap-y-2 border-b border-line py-4 last:border-0 sm:grid-cols-[5.5rem_1fr_auto]">
              <span className={`w-fit rounded px-2 py-0.5 text-xs font-semibold ${TIER[a.tier] ?? TIER.Low}`}>{a.tier}</span>
              <div>
                <p className="font-medium">{a.message}</p>
                <p className="text-xs text-soft">{a.kind === "sla" ? "SLA" : sentence(a.kind)}{a.kind === "emergency" && " (108/112)"}</p>
              </div>
              <div className="flex flex-wrap items-center gap-4">
                {onOpen && a.grievance_id && <CaseLink id={a.grievance_id} onOpen={onOpen} />}
                {a.acknowledged_by
                  ? <span className="text-xs text-soft">Acknowledged by {a.acknowledged_by}</span>
                  : <button type="button" className="btn btn-quiet btn-sm" onClick={() => void ack(a)}>Acknowledge</button>}
              </div>
            </li>
          ))}
        </ul>
      </ListState>
    </section>
  );
}
