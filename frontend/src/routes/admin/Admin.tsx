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

type Tab = "queue" | "review" | "incidents" | "alerts" | "map" | "root_causes" | "silent_zones" | "timeline" | "ledger" | "settings";

const NAV: { id: Tab; label: string }[] = [
  { id: "queue", label: "Queue" },
  { id: "review", label: "Review" },
  { id: "incidents", label: "Incidents" },
  { id: "alerts", label: "Alerts" },
  { id: "map", label: "Map" },
  { id: "root_causes", label: "Root causes" },
  { id: "silent_zones", label: "Silent zones" },
  { id: "timeline", label: "Time-lapse" },
  { id: "ledger", label: "Ledger" },
  { id: "settings", label: "Settings" },
];

export function Admin() {
  const [tab, setTab] = useState<Tab>("queue");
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
    <div className="mx-auto flex max-w-7xl flex-col gap-4 p-4 md:flex-row">
      <aside className="w-full shrink-0 rounded-xl bg-indigo-950 p-3 text-white shadow-sm md:w-56">
        <div className="mb-3 border-b border-indigo-800 pb-2">
          <p className="text-xs uppercase tracking-wider text-amber-300">Officer Console</p>
          <p className="text-xs text-indigo-200">Domain: <strong className="capitalize text-white">{domain}</strong></p>
        </div>
        <nav aria-label="Admin sections" className="flex flex-wrap gap-1 md:flex-col">
          {NAV.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={() => setTab(item.id)}
              className={`rounded-lg px-3 py-1.5 text-left text-xs font-medium transition ${
                tab === item.id ? "bg-amber-500 font-semibold text-indigo-950" : "text-indigo-100 hover:bg-indigo-900"
              }`}
            >
              {item.label}
            </button>
          ))}
        </nav>
      </aside>

      <main className="min-w-0 flex-1 space-y-4">
        {open && <CaseDetail id={open} onClose={() => setOpen(null)} />}
        {tab === "queue" && <Queue key={`q-${refreshKey}`} onOpen={setOpen} />}
        {tab === "review" && <ReviewQueue key={`rv-${refreshKey}`} />}
        {tab === "incidents" && <Incidents key={`in-${refreshKey}`} />}
        {tab === "alerts" && <Alerts key={`al-${refreshKey}`} />}
        {tab === "map" && <MapView key={`mp-${refreshKey}`} />}
        {tab === "root_causes" && <RootCauses key={`rc-${refreshKey}`} />}
        {tab === "silent_zones" && <SilentZones key={`sz-${refreshKey}`} />}
        {tab === "timeline" && <TimeLapse key={`tl-${refreshKey}`} />}
        {tab === "ledger" && <Ledger key={`ld-${refreshKey}`} />}
        {tab === "settings" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 border-l-4 border-l-indigo-900 bg-white p-4 shadow-sm">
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
            <Workload key={`wl-${refreshKey}`} />
          </div>
        )}
      </main>
    </div>
  );
}
