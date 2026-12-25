import { useEffect, useState, useSyncExternalStore } from "react";
import { ApiError, api, session, type AlertRow, type IncidentRow, type OfficerSession, type QueueRow, type ReviewItem } from "../../api/client";
import { Alerts } from "./Alerts";
import { CaseDetail } from "./CaseDetail";
import { Incidents } from "./Incidents";
import { Ledger } from "./Ledger";
import { Login } from "./Login";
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
  const officer = useSyncExternalStore(session.subscribe, session.get);
  const [notice, setNotice] = useState<string | null>(null);
  if (!officer) return <Login notice={notice} />;
  return <Console officer={officer} onNotice={setNotice} />;
}

function Console({ officer, onNotice }: { officer: OfficerSession; onNotice: (notice: string | null) => void }) {
  const isSupervisor = officer.level >= 2;
  const [tab, setTab] = useState<Tab>("queue");
  const [open, setOpen] = useState<string | null>(null);
  const [version, setVersion] = useState(0);  // reloads the lists after an action on a case
  const [domain, setDomain] = useState<string>("district");
  const [switchMsg, setSwitchMsg] = useState<string | null>(null);

  const [qRows, setQRows] = useState<QueueRow[]>([]);
  const [revRows, setRevRows] = useState<ReviewItem[]>([]);
  const [incRows, setIncRows] = useState<IncidentRow[]>([]);
  const [alertRows, setAlertRows] = useState<AlertRow[]>([]);

  useEffect(() => {
    onNotice(null);
    api.health().then((h) => setDomain(h.domain)).catch(() => {});
    api.queue().then(setQRows).catch(() => {});
    api.reviewQueue().then(setRevRows).catch(() => {});
    api.incidents().then(setIncRows).catch(() => {});
    api.alerts(true).then(setAlertRows).catch(() => {});
  }, [onNotice, version]);

  async function toggleDomain(next: string) {
    if (next === domain) return;
    setSwitchMsg(null);
    try {
      const r = await api.switchDomain(next);
      onNotice(`Switched to ${r.domain} (${r.categories} categories). Log in as a ${r.domain} officer.`);
      session.clear();  // the other domain has its own officers
    } catch (e) {
      setSwitchMsg(e instanceof ApiError ? e.message : "switch failed");
    }
  }

  const openCount = qRows.filter((r) => r.status !== "CLOSED").length;
  const atRiskCount = qRows.filter((r) => r.status !== "CLOSED" && new Date(r.due_at).getTime() - Date.now() <= 24 * 36e5).length;
  const emergencyIds = new Set([
    ...qRows.filter((r) => r.emergency).map((r) => r.grievance_id),
    ...alertRows.filter((a) => a.kind === "emergency").map((a) => a.grievance_id),
  ]);
  const emergencyCount = emergencyIds.size;
  const closedCount = qRows.filter((r) => r.status === "CLOSED").length;
  const closureRate = qRows.length ? `${Math.round((closedCount / qRows.length) * 100)}%` : "0%";

  return (
    <div className="mx-auto flex max-w-7xl flex-col gap-4 p-4 md:flex-row">
      <aside className="w-full shrink-0 rounded-xl bg-indigo-950 p-3 text-white shadow-sm md:w-56">
        <div className="mb-3 border-b border-indigo-800 pb-2">
          <p className="text-xs font-bold uppercase tracking-wider text-amber-300">Officer Console</p>
          <p className="text-xs text-indigo-200">Domain: <strong className="capitalize text-white">{domain}</strong></p>
          <div className="mt-1.5 flex rounded-lg bg-indigo-900 p-0.5 text-[11px] font-semibold" role="group" aria-label="Domain switch">
            {(["district", "college"] as const).map((d) => (
              <button
                key={d}
                type="button"
                aria-pressed={domain === d}
                disabled={!isSupervisor}
                title={isSupervisor ? undefined : "Requires a supervisor (L2)"}
                onClick={() => void toggleDomain(d)}
                className={`flex-1 rounded-md px-2 py-1 capitalize transition ${
                  domain === d ? "bg-amber-500 text-indigo-950" : "text-indigo-200 hover:text-white"
                }`}
              >
                {d === "district" ? "District" : "College"}
              </button>
            ))}
          </div>
        </div>
        <div className="mb-3">
          <p className="text-[11px] text-indigo-200">Logged in as</p>
          <p className="text-xs font-semibold">{officer.name}</p>
          <p className="text-[11px] text-indigo-200">{officer.officer_id} · {isSupervisor ? "Supervisor" : "Officer"}</p>
          <button type="button" onClick={() => session.clear()} className="mt-1 rounded-lg bg-indigo-900 px-2 py-1 text-xs hover:bg-indigo-800">Log out</button>
          {switchMsg && <p role="alert" className="mt-1 text-[11px] text-amber-300">{switchMsg}</p>}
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
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
          {[
            { label: "Open cases", value: openCount, tone: "border-indigo-900" },
            { label: "At-risk SLA", value: atRiskCount, tone: atRiskCount > 0 ? "border-red-600" : "border-stone-300" },
            { label: "Review items", value: revRows.length, tone: "border-amber-500" },
            { label: "Open incidents", value: incRows.length, tone: "border-sky-600" },
            { label: "Emergency flags", value: emergencyCount, tone: emergencyCount > 0 ? "border-red-600" : "border-stone-300" },
            { label: "Verified closure", value: closureRate, tone: "border-emerald-600" },
          ].map((k) => (
            <div key={k.label} className={`rounded-xl border border-stone-200 border-t-4 ${k.tone} bg-white p-3 shadow-sm`}>
              <div className="text-[11px] font-medium text-slate-500">{k.label}</div>
              <div className="mt-0.5 text-lg font-bold text-indigo-950">{k.value}</div>
            </div>
          ))}
        </div>

        {open && <CaseDetail id={open} onClose={() => setOpen(null)} onChanged={() => setVersion((v) => v + 1)} />}
        {tab === "queue" && <Queue onOpen={setOpen} version={version} />}
        {tab === "review" && <ReviewQueue onOpen={setOpen} currentUser={officer.officer_id} currentLevel={officer.level} />}
        {tab === "incidents" && <Incidents />}
        {tab === "alerts" && <Alerts />}
        {tab === "map" && <MapView />}
        {tab === "root_causes" && <RootCauses />}
        {tab === "silent_zones" && <SilentZones />}
        {tab === "timeline" && <TimeLapse />}
        {tab === "ledger" && <Ledger />}
        {tab === "settings" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 border-l-4 border-l-indigo-900 bg-white p-4 shadow-sm">
              <div className="text-sm text-slate-700">Logged in as <strong>{officer.officer_id}</strong></div>
              <div className="flex items-center gap-2 text-sm">
                <span className="font-semibold text-indigo-950">Domain:</span>
                {(["district", "college"] as const).map((d) => (
                  <button key={d} type="button" disabled={!isSupervisor} onClick={() => void toggleDomain(d)}
                    className={`rounded-lg px-3 py-1 text-xs font-semibold capitalize ${domain === d ? "bg-amber-500 text-indigo-950 shadow-sm" : "border border-stone-200 bg-white text-slate-700 hover:bg-stone-50"}`}>
                    {d}
                  </button>
                ))}
              </div>
            </div>
            <Workload />
          </div>
        )}
      </main>
    </div>
  );
}
