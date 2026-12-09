import { useEffect, useState } from "react";
import { ApiError, api, userId } from "../../api/client";
import { Alerts } from "./Alerts";
import { CaseDetail } from "./CaseDetail";
import { Incidents } from "./Incidents";
import { Ledger } from "./Ledger";
import { MapView } from "./MapView";
import { Queue } from "./Queue";
import { ReviewQueue } from "./ReviewQueue";
import { RootCauses } from "./RootCauses";
import { SilentZones } from "./SilentZones";
import { TimeLapse } from "./TimeLapse";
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
    <div className="mx-auto max-w-7xl space-y-4 p-4">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 border-l-4 border-l-indigo-900 bg-white p-3 shadow-sm">
        <label className="text-sm font-medium text-indigo-950">Officer user ID (demo auth, sent as X-User-Id):
          <input className="ml-2 rounded-lg border border-stone-200 p-1 text-sm" value={user} onChange={(e) => { setUser(e.target.value); userId.set(e.target.value); }} />
        </label>
        <div className="flex items-center gap-2 text-sm">
          <span className="font-semibold text-indigo-950">Domain:</span>
          {(["district", "college"] as const).map((d) => (
            <button key={d} type="button" onClick={() => void toggleDomain(d)}
              className={`rounded-lg px-3 py-1 text-xs font-semibold capitalize ${domain === d ? "bg-amber-500 text-indigo-950 shadow-sm" : "border border-stone-200 bg-white text-slate-700 hover:bg-stone-50"}`}>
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
      <RootCauses key={`rc-${refreshKey}`} />
      <div key={`st-${refreshKey}`} className="grid gap-4 md:grid-cols-2"><SilentZones /><TimeLapse /></div>
    </div>
  );
}
