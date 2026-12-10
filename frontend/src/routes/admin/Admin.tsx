import { useEffect, useState } from "react";
import { ApiError, api, userId, type AlertRow, type IncidentRow, type QueueRow, type ReviewItem, type Workload as WorkloadRow } from "../../api/client";
import { Alerts } from "./Alerts";
import { CaseDetail } from "./CaseDetail";
import { DecisionCore } from "./DecisionCore";
import { Incidents } from "./Incidents";
import { Ledger } from "./Ledger";
import { MapView } from "./MapView";
import { Queue } from "./Queue";
import { ReviewQueue } from "./ReviewQueue";
import { RootCauses } from "./RootCauses";
import { SilentZones } from "./SilentZones";
import { TimeLapse } from "./TimeLapse";
import { Workload } from "./Workload";

type Tab = "queue" | "review" | "incidents" | "alerts" | "map" | "root_causes" | "decision_core" | "silent_zones" | "timeline" | "ledger" | "settings";

const NAV: { id: Tab; label: string }[] = [
  { id: "queue", label: "Queue" },
  { id: "review", label: "Review" },
  { id: "incidents", label: "Incidents" },
  { id: "alerts", label: "Alerts" },
  { id: "map", label: "Map" },
  { id: "root_causes", label: "Root causes" },
  { id: "decision_core", label: "Decision Core" },
  { id: "silent_zones", label: "Silent zones" },
  { id: "timeline", label: "Time-lapse" },
  { id: "ledger", label: "Ledger" },
  { id: "settings", label: "Settings" },
];

export function Admin() {
  const urlTab = typeof window !== "undefined" ? new URLSearchParams(window.location.search).get("tab") : null;
  const validTab = NAV.some((n) => n.id === urlTab) ? (urlTab as Tab) : "queue";
  const [tab, setTab] = useState<Tab>(validTab);
  const [user, setUser] = useState(userId.get());
  const [userLevel, setUserLevel] = useState(userId.getLevel());
  const [officers, setOfficers] = useState<WorkloadRow[]>([]);
  const [open, setOpen] = useState<string | null>(null);
  const [domain, setDomain] = useState<string>("district");
  const [demoMode, setDemoMode] = useState<boolean>(false);
  const [demoClip, setDemoClip] = useState<string>("1");
  const [demoMsg, setDemoMsg] = useState<string | null>(null);
  const [switchMsg, setSwitchMsg] = useState<string | null>(null);
  const [refreshKey, setRefreshKey] = useState(0);

  const [qRows, setQRows] = useState<QueueRow[]>([]);
  const [revRows, setRevRows] = useState<ReviewItem[]>([]);
  const [incRows, setIncRows] = useState<IncidentRow[]>([]);
  const [alertRows, setAlertRows] = useState<AlertRow[]>([]);

  useEffect(() => {
    api.health().then((h) => {
      setDomain(h.domain);
      setDemoMode(Boolean(h.demo_mode));
    }).catch(() => {});
    api.workload().then((w) => {
      setOfficers(w);
      const cur = userId.get();
      if (cur && w.length > 0 && !w.some((o) => o.officer_id === cur)) {
        const sup = w.find((o) => o.level >= 2) ?? w[0];
        setUser(sup.officer_id);
        setUserLevel(sup.level);
        userId.set(sup.officer_id);
        userId.setLevel(sup.level);
      } else if (cur) {
        const found = w.find((o) => o.officer_id === cur);
        if (found) {
          setUserLevel(found.level);
          userId.setLevel(found.level);
        }
      }
    }).catch(() => {});
    api.queue().then(setQRows).catch(() => {});
    api.reviewQueue().then(setRevRows).catch(() => {});
    api.incidents().then(setIncRows).catch(() => {});
    api.alerts(true).then(setAlertRows).catch(() => {});
  }, [refreshKey]);

  function selectOfficer(id: string, list: WorkloadRow[] = officers) {
    setUser(id);
    userId.set(id);
    const found = list.find((o) => o.officer_id === id);
    const lvl = found ? found.level : 0;
    setUserLevel(lvl);
    userId.setLevel(lvl);
  }

  async function toggleDomain(next: string) {
    setSwitchMsg(null);
    try {
      const r = await api.switchDomain(next);
      setDomain(r.domain);
      const newOfficers = await api.workload().catch(() => []);
      setOfficers(newOfficers);
      const sup = newOfficers.find((o) => o.level >= 2) ?? newOfficers[0];
      if (sup) selectOfficer(sup.officer_id, newOfficers);
      else selectOfficer("", newOfficers);
      setRefreshKey((k) => k + 1);
      setSwitchMsg(`Switched to ${r.domain} (${r.categories} categories)`);
    } catch (e) {
      setSwitchMsg(e instanceof ApiError ? e.message : "switch failed (select Login as officer first)");
    }
  }

  async function runAdvance(hours: number) {
    setDemoMsg(null);
    try {
      const r = await api.watchdogTick(hours);
      setRefreshKey((k) => k + 1);
      setDemoMsg(
        `Clock +${hours}h -> ${r.clock.slice(0, 19)} · reminders ${r.reminders}, workload ${r.workload_suggestions}, escalations ${r.escalations}, finalised ${r.finalised}`
      );
    } catch (e) {
      setDemoMsg(e instanceof ApiError ? e.message : "watchdog tick failed (choose an officer first)");
    }
  }

  async function runResetClip() {
    setDemoMsg(null);
    try {
      const clipNum = demoClip === "all" ? undefined : Number(demoClip);
      const r = await api.demoReset(clipNum);
      setRefreshKey((k) => k + 1);
      setDemoMsg(`Reset clip ${r.clip ?? "all"} (${r.grievances} grievances)`);
    } catch (e) {
      setDemoMsg(e instanceof ApiError ? e.message : "reset failed (choose an officer first)");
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
          <label className="block text-[11px] text-indigo-200">
            Login as (demo login)
            <select
              aria-label="Login as (demo login)"
              value={user}
              onChange={(e) => selectOfficer(e.target.value)}
              className="mt-1 w-full rounded-lg bg-indigo-900 px-2 py-1 text-xs text-white"
            >
              <option value="">-- Choose an officer --</option>
              {officers.map((o) => (
                <option key={o.officer_id} value={o.officer_id}>
                  {o.officer_id} · {o.name} ({o.department_id} {o.level >= 2 ? "Supervisor" : "Officer"})
                </option>
              ))}
            </select>
          </label>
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
        {!user && (
          <div role="status" className="rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm font-medium text-amber-950">
            Choose an officer to act (demo login in the sidebar).
          </div>
        )}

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

        {open && <CaseDetail id={open} demoMode={demoMode} refreshKey={refreshKey} onClose={() => setOpen(null)} />}
        {tab === "queue" && <Queue key={`q-${refreshKey}`} onOpen={setOpen} />}
        {tab === "review" && <ReviewQueue key={`rv-${refreshKey}`} onOpen={setOpen} currentUser={user} currentLevel={userLevel} demoMode={demoMode} />}
        {tab === "incidents" && <Incidents key={`in-${refreshKey}`} onOpen={setOpen} />}
        {tab === "alerts" && <Alerts key={`al-${refreshKey}`} />}
        {tab === "map" && <MapView key={`mp-${refreshKey}`} />}
        {tab === "root_causes" && <RootCauses key={`rc-${refreshKey}`} />}
        {tab === "decision_core" && <DecisionCore key={`dc-${refreshKey}`} cases={qRows} />}
        {tab === "silent_zones" && <SilentZones key={`sz-${refreshKey}`} />}
        {tab === "timeline" && <TimeLapse key={`tl-${refreshKey}`} />}
        {tab === "ledger" && <Ledger key={`ld-${refreshKey}`} />}
        {tab === "settings" && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-stone-200 border-l-4 border-l-indigo-900 bg-white p-4 shadow-sm">
              <div className="text-sm text-slate-700">Active demo officer: <strong>{user || "none"}</strong></div>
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
            {demoMode && (
              <div className="rounded-xl border border-amber-300 border-l-4 border-l-amber-500 bg-white p-4 shadow-sm">
                <div className="mb-2 flex items-center gap-2">
                  <h3 className="text-sm font-bold text-indigo-950">Demo Controls</h3>
                  <span className="rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-900">demo</span>
                </div>
                <div className="flex flex-wrap items-center gap-2 text-xs">
                  <button
                    type="button"
                    onClick={() => void runAdvance(6)}
                    className="rounded-lg bg-indigo-950 px-3 py-1.5 font-semibold text-white hover:bg-indigo-900"
                  >
                    Advance clock +6 h
                  </button>
                  <button
                    type="button"
                    onClick={() => void runAdvance(24)}
                    className="rounded-lg bg-indigo-950 px-3 py-1.5 font-semibold text-white hover:bg-indigo-900"
                  >
                    +1 day
                  </button>
                  <label className="ml-2 flex items-center gap-1.5 font-medium text-slate-700">
                    <span>Reset clip state</span>
                    <select
                      aria-label="Reset clip state"
                      value={demoClip}
                      onChange={(e) => setDemoClip(e.target.value)}
                      className="rounded-lg border border-stone-300 bg-white px-2 py-1 text-xs"
                    >
                      <option value="1">Clip 1 (Intake & Shield)</option>
                      <option value="2">Clip 2 (Decision Core)</option>
                      <option value="3">Clip 3 (Duplicates)</option>
                      <option value="4">Clip 4 (SLA Watchdog)</option>
                      <option value="5">Clip 5 (Closure Verification)</option>
                      <option value="6">Clip 6 (Graph & Insights)</option>
                      <option value="all">Full demo</option>
                    </select>
                  </label>
                  <button
                    type="button"
                    onClick={() => void runResetClip()}
                    className="rounded-lg border border-amber-500 bg-amber-50 px-3 py-1.5 font-semibold text-indigo-950 hover:bg-amber-100"
                  >
                    Reset
                  </button>
                </div>
                {demoMsg && <p className="mt-2 text-xs text-slate-600">{demoMsg}</p>}
              </div>
            )}
            <Workload key={`wl-${refreshKey}`} />
          </div>
        )}
      </main>
    </div>
  );
}
