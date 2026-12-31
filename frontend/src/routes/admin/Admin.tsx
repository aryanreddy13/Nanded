import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { ApiError, api, session, type AlertRow, type IncidentRow, type OfficerSession, type QueueRow, type ReviewItem } from "../../api/client";
import { SafePart } from "../../components/SafePart";
import { Mark } from "../../components/Bridge";
import { LangPicker } from "../../components/LangPicker";
import { staffText } from "../../i18n/staff";
import { useLang } from "../../i18n/useLang";
import { Alerts } from "./Alerts";
import { AssessmentRequests } from "./AssessmentRequests";
import { CaseDetail } from "./CaseDetail";
import { Departments } from "./Departments";
import { Escalations } from "./Escalations";
import { HotspotsExt06 } from "./HotspotsExt06";
import { Incidents } from "./Incidents";
import { Ledger } from "./Ledger";
import { Login } from "./Login";
import { MapView } from "./MapView";
import { NewTask } from "./NewTask";
import { Overview } from "./Overview";
import { Policy } from "./Policy";
import { Queue } from "./Queue";
import { ReviewQueue } from "./ReviewQueue";
import { RootCauses } from "./RootCauses";
import { SecurityEvents } from "./SecurityEvents";
import { SilentZones } from "./SilentZones";
import { TimeLapse } from "./TimeLapse";
import { Unidentified } from "./Unidentified";
import { VerificationQueue } from "./VerificationQueue";
import { Workload } from "./Workload";

const REFRESH_MS = 10_000;

type Tab = "overview" | "unidentified" | "assessments" | "queue" | "escalations" | "departments" | "review" | "verification" | "hotspots" | "incidents" | "alerts" | "map" | "root_causes" | "silent_zones" | "timeline" | "ledger" | "security" | "officers" | "policy";

/** A department does its own work; `own` is what a section is called there, `ownOnly` one the supervisor has no use for. */
const NAV: { group: string; supOnly?: boolean; items: { id: Tab; label: string; own?: string; supOnly?: boolean; ownOnly?: boolean }[] }[] = [
  { group: "Workspace", items: [
    { id: "overview", label: "Overview" },
    { id: "unidentified", label: "Uncategorised", supOnly: true },
    { id: "queue", label: "Grievances", own: "Our cases" },
    { id: "escalations", label: "Priority & escalation", supOnly: true },
    { id: "departments", label: "Department tasks", own: "Our tasks" },
    { id: "assessments", label: "Is this ours?", ownOnly: true },
    { id: "hotspots", label: "Hotspots & Inspections", supOnly: true },
    { id: "alerts", label: "Alerts", supOnly: true },
  ] },
  { group: "Supervision", supOnly: true, items: [
    { id: "review", label: "Review" }, { id: "verification", label: "Verification" }, { id: "incidents", label: "Incidents" },
  ] },
  { group: "Patterns", supOnly: true, items: [
    { id: "map", label: "Map" }, { id: "root_causes", label: "Root causes" }, { id: "silent_zones", label: "Silent zones" }, { id: "timeline", label: "Time-lapse" },
  ] },
  { group: "Office", supOnly: true, items: [
    { id: "officers", label: "Workload" }, { id: "policy", label: "Policy" }, { id: "security", label: "Security" }, { id: "ledger", label: "Audit ledger" },
  ] },
];

export function Admin() {
  const officer = useSyncExternalStore(session.subscribe, session.get);
  const [notice, setNotice] = useState<string | null>(null);
  if (!officer) return <Login notice={notice} />;
  return <Console officer={officer} onNotice={setNotice} />;
}

function Console({ officer, onNotice }: { officer: OfficerSession; onNotice: (notice: string | null) => void }) {
  const isSupervisor = officer.level >= 2;
  const [lang] = useLang();
  const say = (text: string) => staffText(lang, text);
  const [tab, setTab] = useState<Tab>("overview");
  const [open, setOpen] = useState<string | null>(null);
  const [version, setVersion] = useState(0);  // reloads the lists after an action on a case
  const [domain, setDomain] = useState<string>("district");
  const [switchMsg, setSwitchMsg] = useState<string | null>(null);

  const [qRows, setQRows] = useState<QueueRow[]>([]);
  const [revRows, setRevRows] = useState<ReviewItem[]>([]);
  const [incRows, setIncRows] = useState<IncidentRow[]>([]);
  const [alertRows, setAlertRows] = useState<AlertRow[]>([]);
  const [unplaced, setUnplaced] = useState(0);
  const [asked, setAsked] = useState(0);

  useEffect(() => {
    onNotice(null);
    api.health().then((h) => setDomain(h.domain)).catch(() => {});
    api.queue().then(setQRows).catch(() => {});
    if (!isSupervisor) { api.assessmentRequests().then((r) => setAsked(r.filter((x) => !x.answered_at).length)).catch(() => {}); return; }
    api.unidentified().then((r) => setUnplaced(r.length)).catch(() => {});
    api.reviewQueue().then(setRevRows).catch(() => {});
    api.incidents().then(setIncRows).catch(() => {});
    api.alerts(true).then(setAlertRows).catch(() => {});
  }, [onNotice, version, isSupervisor]);

  const refresh = useCallback(() => setVersion((v) => v + 1), []);
  const [news, setNews] = useState(0);  // reads the open case again
  const heard = useCallback(() => { refresh(); setNews((n) => n + 1); }, [refresh]);
  useEffect(() => {  // other people act on cases too
    const timer = setInterval(() => { if (!document.hidden) refresh(); }, REFRESH_MS);
    const back = () => { if (!document.hidden) refresh(); };
    document.addEventListener("visibilitychange", back);
    return () => { clearInterval(timer); document.removeEventListener("visibilitychange", back); };
  }, [refresh]);

  async function toggleDomain(next: string) {
    if (next === domain) return;
    setSwitchMsg(null);
    try {
      const r = await api.switchDomain(next);
      onNotice(`Switched to ${r.domain} (${r.categories} categories). Choose a ${r.domain} department.`);
      session.clear();  // the other domain has its own departments
    } catch (e) {
      setSwitchMsg(e instanceof ApiError ? e.message : "The domain could not be switched. Try again.");
    }
  }

  const openCount = qRows.filter((r) => r.status !== "CLOSED").length;
  const soon = (iso: string) => new Date(iso).getTime() - Date.now() <= 24 * 36e5;
  const atRiskCount = qRows.filter((r) => r.status !== "CLOSED" && (soon(r.due_at) || (r.rework && r.status !== "PROVISIONALLY_CLOSED" && soon(r.rework.due_at)))).length;
  const waitingCount = qRows.filter((r) => r.handover?.waiting && (isSupervisor || r.officer_id === officer?.officer_id)).length;
  const emergencyIds = new Set([
    ...qRows.filter((r) => r.emergency).map((r) => r.grievance_id),
    ...alertRows.filter((a) => a.kind === "emergency").map((a) => a.grievance_id),
  ]);
  const emergencyCount = emergencyIds.size;
  const closedCount = qRows.filter((r) => r.status === "CLOSED").length;
  const closureRate = qRows.length ? `${Math.round((closedCount / qRows.length) * 100)}%` : "0%";

  const counts: Partial<Record<Tab, number>> = { queue: openCount, unidentified: unplaced, assessments: asked, review: revRows.filter((r) => !["unidentified", "transfer"].includes(r.kind)).length, alerts: alertRows.length, incidents: incRows.length };
  const facts = [
    { label: "Open cases", value: openCount },
    { label: isSupervisor ? "Not accepted yet" : "Waiting for you to accept", value: waitingCount, urgent: !isSupervisor && waitingCount > 0 },
    { label: "Due within 24 h or overdue", value: atRiskCount, urgent: atRiskCount > 0 },
    { label: "Emergency flags", value: emergencyCount, urgent: emergencyCount > 0 },
    { label: "Verified closure", value: closureRate },
  ];

  return (
    <div className="flex min-h-dvh flex-col lg:grid lg:grid-cols-[15.5rem_1fr]">
      <aside lang={lang} className="on-dark flex flex-col bg-road-deep text-white lg:sticky lg:top-0 lg:h-dvh lg:overflow-y-auto">
        <div className="hidden items-center gap-2.5 px-5 pt-6 text-[1.25rem] leading-none font-bold lg:flex"><Mark size={30} />Nyaya Setu</div>
        <nav aria-label="Admin sections" className="scroll-x flex gap-1 overflow-x-auto px-3 py-3 lg:mt-4 lg:flex-1 lg:flex-col lg:gap-5 lg:overflow-visible">
          {NAV.filter((g) => !g.supOnly || isSupervisor).map((g) => (
            <div key={g.group} role="group" aria-label={g.group} className="flex gap-1 lg:flex-col lg:gap-0.5">
              <span aria-hidden="true" className="hidden px-3 pb-1 text-xs text-[#a9c9bc] lg:block">{say(g.group)}</span>
              {g.items.filter((item) => (isSupervisor ? !item.ownOnly : !item.supOnly)).map((item) => (
                <button
                  key={item.id}
                  type="button"
                  aria-current={tab === item.id ? "page" : undefined}
                  onClick={() => setTab(item.id)}
                  className={`flex min-h-10 items-center justify-between gap-3 rounded-lg px-3 font-medium whitespace-nowrap ${
                    tab === item.id ? "bg-white font-semibold text-road-deep" : "text-white hover:bg-road"
                  }`}
                >
                  {say((!isSupervisor && item.own) || item.label)}
                  {!!counts[item.id] && <span className={`text-xs ${tab === item.id ? "" : "text-[#cfe3da]"}`}>{counts[item.id]}</span>}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="flex flex-wrap items-center gap-x-6 gap-y-3 bg-[#052f23] px-5 py-4 lg:block lg:space-y-4">
          <div className="leading-tight">
            <p className="font-semibold">{officer.name}</p>
            <p className="mt-0.5 text-xs text-[#cfe3da]">{isSupervisor ? say("Sees every department") : `${say("Login ID")} ${officer.login_id ?? officer.officer_id}`}</p>
          </div>
          <div className="flex rounded-lg bg-road-deep p-1 lg:w-full" role="group" aria-label="Domain switch">
            {(["district", "college"] as const).map((d) => (
              <button
                key={d}
                type="button"
                aria-pressed={domain === d}
                disabled={!isSupervisor}
                title={isSupervisor ? undefined : say("Only the supervisor can switch")}
                onClick={() => void toggleDomain(d)}
                className={`min-h-9 flex-1 rounded-md px-3 text-xs font-semibold ${domain === d ? "bg-white text-ink" : "text-[#cfe3da] enabled:hover:text-white"}`}
              >
                {say(d === "district" ? "District" : "College")}
              </button>
            ))}
          </div>
          <button type="button" onClick={() => session.clear()} className="font-medium underline decoration-1 underline-offset-4 hover:decoration-2">{say("Log out")}</button>
          {switchMsg && <p role="alert" className="text-xs font-semibold">{switchMsg}</p>}
        </div>
      </aside>

      <div className="contents min-w-0 lg:block">
      {/* First on a phone, above the menu; beside it on a wide screen. It stays in sight. */}
      <div className="sticky top-0 z-20 -order-1 flex h-14 items-center gap-2.5 bg-road-deep px-4 text-[1.125rem] leading-none font-bold whitespace-nowrap text-white md:px-8 lg:border-b lg:border-line lg:bg-white lg:px-10">
        <span aria-hidden="true" className="flex items-center gap-2.5 lg:hidden"><Mark size={28} />Nyaya Setu</span>
        <LangPicker />
      </div>
      <main className="min-w-0 px-4 py-6 md:px-8 lg:px-10">
        <div className="mb-8 flex flex-wrap gap-x-10 gap-y-2 border-b border-line pb-5">
          {facts.map((k) => (
            <p key={k.label} className="flex items-baseline gap-2">
              <strong className={`text-[1.375rem] leading-none font-bold ${k.urgent ? "text-red-600" : ""}`}>{k.value}</strong>
              <span className="text-soft">{say(k.label)}</span>
            </p>
          ))}
        </div>

        <NewTask officer={officer.officer_id} onOpen={setOpen} onNew={heard} />
        {open && <SafePart key={`case-${open}`}><CaseDetail key={open} id={open} news={news} onClose={() => setOpen(null)} onChanged={refresh} /></SafePart>}
        <SafePart key={tab}>
        {tab === "overview" && <Overview onOpen={setOpen} onNavigate={(t) => setTab(t)} version={version} />}
        {tab === "unidentified" && isSupervisor && <Unidentified onOpen={setOpen} version={version} onChanged={refresh} />}
        {tab === "assessments" && !isSupervisor && <AssessmentRequests me={officer.officer_id} version={version} onChanged={refresh} />}
        {tab === "queue" && <Queue onOpen={setOpen} version={version} />}
        {tab === "escalations" && isSupervisor && <Escalations onOpen={setOpen} version={version} />}
        {tab === "departments" && <Departments onOpen={setOpen} officer={officer.officer_id} own={!isSupervisor} version={version} />}
        {tab === "review" && <ReviewQueue onOpen={setOpen} currentUser={officer.officer_id} currentLevel={officer.level} version={version} onDecided={refresh} />}
        {tab === "verification" && isSupervisor && <VerificationQueue onOpen={setOpen} version={version} onChanged={refresh} />}
        {tab === "incidents" && <Incidents onOpen={setOpen} supervisor={isSupervisor} />}
        {tab === "alerts" && isSupervisor && <Alerts onOpen={setOpen} version={version} />}
        {tab === "hotspots" && isSupervisor && <HotspotsExt06 onOpen={setOpen} version={version} />}
        {tab === "map" && <MapView />}
        {tab === "root_causes" && <RootCauses />}
        {tab === "silent_zones" && <SilentZones />}
        {tab === "timeline" && <TimeLapse />}
        {tab === "ledger" && <Ledger />}
        {tab === "policy" && isSupervisor && <Policy onOpen={setOpen} onChanged={refresh} />}
        {tab === "security" && isSupervisor && <SecurityEvents onOpen={setOpen} version={version} />}
        {tab === "officers" && <Workload version={version} />}
        </SafePart>
      </main>
      </div>
    </div>
  );
}
