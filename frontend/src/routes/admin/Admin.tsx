import { useEffect, useState } from "react";
import { ApiError, api, userId } from "../../api/client";
import { Alerts } from "./Alerts";
import { CaseDetail } from "./CaseDetail";
import { Incidents } from "./Incidents";
import { Ledger } from "./Ledger";
import { MapView } from "./MapView";
import { Queue } from "./Queue";
import { ReviewQueue } from "./ReviewQueue";
import { Workload } from "./Workload";

export function Admin() {
  const [user, setUser] = useState(userId.get());
  const [open, setOpen] = useState<string | null>(null);
  const [domain, setDomain] = useState<string>("district");
  const [switchMsg, setSwitchMsg] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    api.health().then((h) => setDomain(h.domain)).catch(() => {});
  }, []);

  async function toggleDomain(next: string) {
    setSwitchMsg(null);
    try {
      const r = await api.switchDomain(next);
      setDomain(r.domain);
      setRefreshKey((k) => k + 1);
      setSwitchMsg(`Switched to ${r.domain} (${r.categories} categories)`);
    } catch (e) {
      setSwitchMsg(e instanceof ApiError ? e.message : "switch failed (set Officer user ID first)");
    }
  }

  return (
    <div className="space-y-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded border bg-white p-3">
        <label className="text-sm">Officer user ID (demo auth, sent as X-User-Id):
          <input className="ml-2 rounded border p-1" value={user} onChange={(e) => { setUser(e.target.value); userId.set(e.target.value); }} />
        </label>
        <div className="flex items-center gap-2 text-sm">
          <span className="font-medium">Domain:</span>
          {(["district", "college"] as const).map((d) => (
            <button key={d} type="button" onClick={() => void toggleDomain(d)}
              className={`rounded px-2.5 py-1 capitalize ${domain === d ? "bg-slate-800 text-white" : "border bg-white"}`}>
              {d}
            </button>
          ))}
          {switchMsg && <span className="text-xs text-slate-600">{switchMsg}</span>}
        </div>
      </div>
      {open && <CaseDetail id={open} onClose={() => setOpen(null)} />}
      <Queue key={`q-${refreshKey}`} onOpen={setOpen} />
      <div key={`r-${refreshKey}`} className="grid gap-4 md:grid-cols-2"><ReviewQueue /><div className="space-y-4"><Ledger /><Workload /></div></div>
      <div key={`a-${refreshKey}`} className="grid gap-4 md:grid-cols-2"><Alerts /><Incidents /></div>
      <MapView key={`m-${refreshKey}`} />
    </div>
  );
}
