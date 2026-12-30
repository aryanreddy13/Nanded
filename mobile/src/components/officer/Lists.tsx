import * as Clipboard from "expo-clipboard";
import { useEffect, useState } from "react";
import { Pressable, View } from "react-native";
import type { DeadlineStatus, OfficerOverview, QueueRow, Verify } from "../../../../frontend/src/api/types";
import { staff } from "../../lib/staff";
import { color } from "../../lib/theme";
import { Button, Card, Field, LinkButton, Notice, T } from "../ui";
import { Bar, Bold, CaseLink, Fact, Fold, Head, ListState, Priority, Row, Section, Select, Soft, failure, sentence, statusName, useLoad, when } from "./kit";

export type SectionId = "overview" | "queue" | "departments" | "hotspots" | "alerts" | "review" | "verification" | "incidents" | "map" | "root_causes" | "silent_zones" | "timeline" | "officers" | "policy" | "security" | "ledger";
interface Props { onOpen: (id: string) => void; version: number }

export function Overview({ onOpen, version, onNavigate, sup }: Props & { onNavigate: (s: SectionId) => void; sup: boolean }) {
  const { data, failed, reload } = useLoad(staff.overview, version);
  const rows = useLoad(staff.queue, version);
  const c = data?.counts;
  const cards: [string, keyof OfficerOverview["counts"], SectionId, boolean?][] = [
    ["Assigned grievances", "assigned_grievances", "queue"], ["New needing attention", "new_attention", "queue", true], ["Pending tasks", "pending_tasks", "departments"], ["In-progress tasks", "in_progress_tasks", "departments"],
    ["Blocked tasks", "blocked_tasks", "departments", true], ["Overdue tasks", "overdue_tasks", "departments", true], ["Awaiting citizen", "awaiting_citizen_response", "queue"],
    ["Awaiting verification", "awaiting_verification", sup ? "verification" : "queue", true], ["Pending inspections", "pending_inspections", "hotspots"],
  ];
  const soon = (iso: string) => new Date(iso).getTime() - Date.now() <= 24 * 36e5;
  const all = rows.data ?? [], open = all.filter((r) => r.status !== "CLOSED");
  return (
    <>
      <Head title="Overview" note={data ? `${data.officer.role}, ${data.officer.department_name}. Talukas: ${data.officer.jurisdiction_talukas.join(", ")}` : undefined} />
      <ListState data={data && [data]} failed={failed} reload={() => void reload()} empty="">
        <Card>
          <Row>
            <Fact name="Open cases">{open.length}</Fact>
            <Fact name="Due within 24 h or overdue">{open.filter((r) => soon(r.due_at) || (r.rework && r.status !== "PROVISIONALLY_CLOSED" && soon(r.rework.due_at))).length}</Fact>
            <Fact name="Emergency flags">{all.filter((r) => r.emergency).length}</Fact>
            <Fact name="Verified closure">{all.length ? Math.round(((all.length - open.length) / all.length) * 100) : 0}%</Fact>
          </Row>
        </Card>
        <Row>
          {c && cards.map(([label, key, to, urgent]) => (
            <Pressable key={key} accessibilityRole="button" accessibilityLabel={`${label}: ${c[key]}`} onPress={() => onNavigate(to)} style={{ flexGrow: 1, flexBasis: "45%", backgroundColor: color.white, borderRadius: 14, padding: 14 }}>
              <T weight="bold" size={26} tone={urgent && c[key] > 0 ? color.red : color.ink}>{c[key]}</T><Soft>{label}</Soft>
            </Pressable>
          ))}
        </Row>
        <Section title="What to do first">
          {data?.priority_queue.length === 0 && <Soft>Nothing urgent right now.</Soft>}
          {data?.priority_queue.map((i, n) => <View key={n}><Bold>{i.action}</Bold><CaseLink id={i.grievance_id} onOpen={onOpen} /><Soft>{[i.category_id, i.location, statusName(i.status), sentence(i.priority)].filter(Boolean).join(", ")}</Soft></View>)}
        </Section>
        <Section title="Recent activity">
          {data?.recent_activity.length === 0 && <Soft>No recent activity.</Soft>}
          {data?.recent_activity.map((e, n) => <View key={n}><CaseLink id={e.grievance_id} onOpen={onOpen} /><T><Bold>{statusName(e.to_status)}</Bold>{e.note && `: ${e.note}`}</T><Soft>{when(e.at)}</Soft></View>)}
        </Section>
      </ListState>
    </>
  );
}

function countdown(iso: string): { label: string; late: boolean } {
  const ms = new Date(iso).getTime() - Date.now(), hrs = Math.round(Math.abs(ms) / 36e5), d = Math.floor(hrs / 24);
  const span = d ? `${d}d ${hrs % 24}h` : `${hrs}h`;
  return ms < 0 ? { label: `overdue by ${span}`, late: true } : { label: `due in ${span}`, late: ms <= 24 * 36e5 };
}
/** Both deadlines of a reopened case: the rework is what is worked on now, and the original one still counts. */
function deadlines(r: QueueRow): { label: string; late: boolean }[] {
  if (r.status === "CLOSED") return [{ label: r.original_status === ("missed" as DeadlineStatus) ? "Done, original deadline missed" : "Done", late: false }];
  if (!r.rework) { const c = countdown(r.due_at); return [{ ...c, label: sentence(c.label) }]; }
  const a = countdown(r.rework.due_at), b = countdown(r.due_at);
  return [r.status === "PROVISIONALLY_CLOSED" ? { label: "Rework done, waiting for the citizen", late: false } : { ...a, label: `Rework ${a.label}` }, { ...b, label: `Original ${b.label}` }];
}

const PAGE = 25;
export function Queue({ onOpen, version }: Props) {
  const { data, failed, reload } = useLoad(staff.queue, version);
  const [search, setSearch] = useState("");
  const [f, setF] = useState({ status: "", priority: "", department_id: "", taluka: "" });
  const [shown, setShown] = useState(PAGE);
  const rows = data ?? [];
  const pick = (key: keyof typeof f, name: (v: string) => string) => [...new Set(rows.map((r) => r[key]).filter(Boolean) as string[])].sort().map((v) => ({ value: v, label: name(v) }));
  const q = search.trim().toLowerCase();
  const found = rows.filter((r) => (Object.keys(f) as (keyof typeof f)[]).every((k) => !f[k] || r[k] === f[k]) && (!q || `${r.grievance_id} ${r.summary_en ?? ""} ${r.category_name ?? ""} ${r.department_name ?? ""} ${r.taluka ?? ""}`.toLowerCase().includes(q)));
  const filtering = Boolean(q || Object.values(f).some(Boolean));
  return (
    <>
      <Head title="Grievances" note={data ? `${found.length} of ${rows.length} cases` : undefined} />
      <Field label="Search" placeholder="Number, summary or place" value={search} onChangeText={setSearch} autoCorrect={false} />
      <Fold title="Filters">
        <Select label="Status" none="All statuses" value={f.status} options={pick("status", statusName)} onPick={(status) => setF({ ...f, status })} />
        <Select label="Priority" none="All priorities" value={f.priority} options={pick("priority", sentence)} onPick={(priority) => setF({ ...f, priority })} />
        <Select label="Department" none="All departments" value={f.department_id} options={pick("department_id", (v) => rows.find((r) => r.department_id === v)?.department_name ?? v)} onPick={(department_id) => setF({ ...f, department_id })} />
        <Select label="Taluka" none="All talukas" value={f.taluka} options={pick("taluka", (v) => v)} onPick={(taluka) => setF({ ...f, taluka })} />
      </Fold>
      {filtering && <LinkButton label="Clear filters" onPress={() => { setSearch(""); setF({ status: "", priority: "", department_id: "", taluka: "" }); }} />}
      <ListState data={data && found} failed={failed} reload={() => void reload()} empty={filtering ? "No case matches these filters." : "No cases yet. New complaints appear here as soon as they are registered."}>
        {found.slice(0, shown).map((r) => (
          <Card key={r.grievance_id}>
            <View style={{ gap: 4 }}>
              <CaseLink id={r.grievance_id} onOpen={onOpen} />
              <T>{r.summary_en ?? (r.sensitive ? "Hidden (Shield Mode)" : "No summary")}</T>
              {r.emergency && <Notice kind="emergency" icon="warning-outline" text="Emergency words found, the citizen was shown 108/112" />}
              <Soft>{[r.category_name ?? r.category_id ?? "Not categorised", r.department_name ?? r.department_id, r.taluka, r.sensitive && "sensitive"].filter(Boolean).join(", ")}</Soft>
              <Priority level={r.priority} score={r.priority_score} />
              <Bold>{statusName(r.status)}</Bold>
              {deadlines(r).map((d) => <T key={d.label} size={15} weight={d.late ? "semibold" : "regular"} tone={d.late ? color.red : color.soft}>{d.label}</T>)}
              {r.status !== "CLOSED" && r.delay?.p_miss != null && r.delay.p_miss >= 0.3 && new Date(r.due_at).getTime() > Date.now() && <Soft>{Math.round(r.delay.p_miss * 100)}% chance of missing the deadline (recommendation)</Soft>}
              {!!r.possible_duplicates?.length && <Soft>May repeat {r.possible_duplicates.join(", ")}</Soft>}
              {!!r.incident_id && <Soft>Group {r.incident_id}</Soft>}
              {r.open_alerts?.includes("recurrence") && <Bold>This problem keeps coming back here</Bold>}
              <Fold title="Checks and AI confidence"><T size={15}>{r.policy_summary ?? r.policy_reason ?? "No checks recorded"}</T><Soft>{[r.confidence.value != null && `Confidence ${r.confidence.value.toFixed(2)} (recommendation)`, r.policy_details?.rule_id && `Rule ${r.policy_details.rule_id}`, r.sentiment && `Tone: ${r.sentiment}`].filter(Boolean).join(". ")}</Soft></Fold>
            </View>
          </Card>
        ))}
        {found.length > shown && <Button kind="quiet" label={`Show ${Math.min(PAGE, found.length - shown)} more`} onPress={() => setShown(shown + PAGE)} />}
      </ListState>
    </>
  );
}

export function Alerts({ onOpen, version, onChanged }: Props & { onChanged: () => void }) {
  const { data, failed, reload } = useLoad(() => staff.alerts(), version);
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <>
      <Head title="Alerts" note="Missed deadlines, escalations, emergencies and repeating problems." />
      {msg && <Notice kind="info" text={msg} />}
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No alerts.">
        {(data ?? []).map((a) => (
          <Card key={a.id}>
            <View style={{ gap: 4 }}>
              <T weight="bold" tone={a.tier === "Critical" ? color.red : a.tier === "High" ? "#a34700" : color.ink}>{a.tier}</T>
              <T>{a.message}</T><Soft>{a.kind === "sla" ? "SLA" : sentence(a.kind)}{a.kind === "emergency" && " (108/112)"}</Soft>
              {!!a.grievance_id && <CaseLink id={a.grievance_id} onOpen={onOpen} />}
            </View>
            {a.acknowledged_by ? <Soft>Acknowledged by {a.acknowledged_by}</Soft>
              : <Button kind="quiet" label="Acknowledge" onPress={() => void staff.ackAlert(a.id).then(() => { setMsg(`Acknowledged: ${a.message}`); void reload(); onChanged(); }, (e) => setMsg(failure(e)))} />}
          </Card>
        ))}
      </ListState>
    </>
  );
}

export function Incidents({ onOpen, version }: Props) {
  const { data, failed, reload } = useLoad(staff.incidents, version);
  return (
    <>
      <Head title="Incidents" note="Cases an officer has confirmed are about the same problem. Each case keeps its own number, history and notifications." />
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No incidents yet. Link two cases from Review to start one.">
        {(data ?? []).map((i) => (
          <Section key={i.incident_id} title={i.incident_id}>
            <Soft>{i.distinct_citizens} distinct citizens{i.departments.length > 0 && `, ${i.departments.join(", ")}`}</Soft>
            {i.grievance_ids.map((g) => <View key={g}><CaseLink id={g} onOpen={onOpen} /><Soft>{i.statuses[g] ? statusName(i.statuses[g]) : "Status unknown"}</Soft></View>)}
          </Section>
        ))}
      </ListState>
    </>
  );
}

const DAYS = 30; // the server's window
export function Officers({ version }: { version: number }) {
  const slow = useLoad(staff.bottlenecks, version), people = useLoad(staff.workload, version);
  const behind = slow.data && slow.data.filter((b) => b.load > 1).slice(0, 8);
  const rows = [...(people.data ?? [])].sort((a, b) => b.open / (b.max_load || 1) - a.open / (a.max_load || 1));
  return (
    <>
      <Head title="Where work is piling up" rec note={`Complaints arriving faster than they are resolved, last ${DAYS} days.`} />
      <ListState data={behind} failed={slow.failed} reload={() => void slow.reload()} empty="No department is falling clearly behind in any taluka.">
        <Card>{(behind ?? []).map((b) => <View key={b.department_id + b.taluka}><Bold>{b.department_id}, {b.taluka}</Bold><T>{Math.round(b.arrivals_per_day * DAYS)} arrived, {Math.round(b.resolved_per_day * DAYS)} resolved</T></View>)}</Card>
      </ListState>
      <Head title="Officer workload" note="Open cases against each officer's limit, fullest first." />
      <ListState data={people.data} failed={people.failed} reload={() => void people.reload()} empty="No officers are listed.">
        <Card>{rows.map((r) => <View key={r.officer_id} style={{ gap: 4 }}><T><Bold>{r.name}</Bold> {r.officer_id}</T><Bar part={r.open / (r.max_load || 1)} full={r.open >= r.max_load} /><T size={15} tone={r.open >= r.max_load ? color.red : color.soft}>{r.open} of {r.max_load}{r.open >= r.max_load && ", full"}</T></View>)}</Card>
      </ListState>
    </>
  );
}

const placeName = (v: string) => sentence(v.split("@")[0]) + (v.includes("@") ? `, ${v.split("@")[1]}` : "");
const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
export function RootCauses({ version }: { version: number }) {
  const { data, failed, reload } = useLoad(staff.rootCauses, version);
  const [brief, setBrief] = useState<{ id: string; text: string } | null>(null);
  const show = (id: string) => { if (brief?.id === id) setBrief(null); else staff.rootCauseBrief(id).then((r) => setBrief({ id, text: r.brief }), () => setBrief({ id, text: "The brief could not be loaded. Try again." })); };
  return (
    <>
      <Head title="Root causes" rec note="Places and assets that keep causing complaints. One lasting repair here can settle several cases." />
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No place or asset has repeated complaints yet.">
        {(data ?? []).slice(0, 6).map((r) => (
          <Card key={r.id}>
            <View><Bold>{placeName(r.asset_or_location)}</Bold><Soft>{count(r.distinct_citizens, "citizen")}, {count(r.case_ids.length, "case")}. Score {r.fcaw.score.toFixed(2)} ({r.fcaw.tier})</Soft></View>
            <Button kind="quiet" label="Permanent-fix brief" onPress={() => show(r.id)} />
            {brief?.id === r.id && brief.text.split("\n").filter((l) => l.trim() && !l.startsWith("#")).map((l, i) => <T key={i}>{l.replace(/^- /, "").split("**").map((p, j) => (j % 2 ? <Bold key={j}>{p}</Bold> : p))}</T>)}
          </Card>
        ))}
      </ListState>
    </>
  );
}

export function SilentZones({ version }: { version: number }) {
  const { data, failed, reload } = useLoad(staff.silentZones, version);
  const flagged = data && data.filter((r) => r.flagged);
  return (
    <>
      <Head title="Silent zones" note="Talukas that send far fewer complaints than expected. People there may not know how to complain, or may have given up." />
      <ListState data={flagged} failed={failed} reload={() => void reload()} empty={data?.length ? `No silent zones. All ${data.length} talukas are within the expected range.` : "No taluka figures yet."}>
        {(flagged ?? []).map((r) => <Card key={r.taluka}><Bold>{r.taluka}</Bold><Bar part={r.ratio} /><T>{r.observed} complaints, {r.expected} expected</T><Soft>Reply time {r.response_gap_days >= 0 ? "+" : ""}{r.response_gap_days} days against average</Soft></Card>)}
      </ListState>
    </>
  );
}

export function TimeLapse() {
  const { data, failed, reload } = useLoad(staff.timeline);
  const [at, setAt] = useState(0);
  const [playing, setPlaying] = useState(false);
  const n = data?.length ?? 0;
  useEffect(() => { if (!playing || n < 2) return; const id = setInterval(() => setAt((p) => (p + 1 < n ? p + 1 : 0)), 600); return () => clearInterval(id); }, [playing, n]);
  const cur = data?.[at];
  // every place keeps its row and one scale for the whole period, so bars can be compared while it plays
  const totals: Record<string, number> = {};
  let max = 1;
  for (const b of data ?? []) for (const [k, v] of Object.entries(b.by_taluka)) { totals[k] = (totals[k] ?? 0) + v; max = Math.max(max, v); }
  return (
    <>
      <Head title="Time-lapse" note="Complaints week by week, for the talukas with the most." />
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No complaints to show yet.">
        <Row>
          <Button kind="quiet" icon="chevron-back" label="Earlier" disabled={at === 0} onPress={() => setAt(at - 1)} />
          <Button icon={playing ? "pause" : "play"} label={playing ? "Pause" : "Play"} disabled={n < 2} onPress={() => setPlaying(!playing)} />
          <Button kind="quiet" icon="chevron-forward" label="Later" disabled={at >= n - 1} onPress={() => setAt(at + 1)} />
        </Row>
        {cur && (
          <Section title={`Period: ${cur.period}`}>
            <T>{cur.total} total ({cur.open} open, {cur.resolved} resolved)</T>
            {Object.keys(totals).sort((a, b) => totals[b] - totals[a]).slice(0, 8).map((k) => <View key={k} style={{ gap: 3 }}><T size={15}>{k}: {cur.by_taluka[k] ?? 0}</T><Bar part={(cur.by_taluka[k] ?? 0) / max} /></View>)}
          </Section>
        )}
      </ListState>
    </>
  );
}

export function Ledger({ version }: { version: number }) {
  const head = useLoad(staff.head, version);
  const [result, setResult] = useState<Verify | null>(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);
  return (
    <>
      <Head title="Audit ledger" note="Every AI and officer action, each entry sealed to the one before it. If an entry is changed later, the check below finds it." />
      {head.data && (
        <Card>
          <Row><Fact name="Latest entry">{head.data.seq}</Fact><Fact name="Date">{head.data.date}</Fact></Row>
          <View><Soft>Seal</Soft><T size={14} selectable>{head.data.hash}</T></View>
          <Button kind="quiet" icon={copied ? "checkmark" : "copy-outline"} label={copied ? "Copied" : "Copy"} onPress={() => void Clipboard.setStringAsync(head.data!.hash).then(() => setCopied(true))} />
        </Card>
      )}
      <Button label="Verify chain" onPress={() => { setFailed(false); staff.verify().then(setResult, () => { setResult(null); setFailed(true); }); }} />
      {failed && <Notice text="The check could not run. Try again." />}
      {result && <Notice kind={result.ok ? "info" : "emergency"} text={result.ok ? `Chain intact (${result.checked} entries checked)` : `Chain broken at seq ${result.first_broken_seq} (${result.checked} checked)`} />}
    </>
  );
}

export function Security({ onOpen, version }: Props) {
  const [gid, setGid] = useState("");
  const [category, setCategory] = useState("");
  const { data, failed, reload } = useLoad(staff.securityEvents.bind(null, {}), version);
  const rows = data && data.filter((r) => (!gid.trim() || (r.grievance_id ?? "").toLowerCase().includes(gid.trim().toLowerCase())) && (!category || r.category === category));
  return (
    <>
      <Head title="Security" note="Suspicious text in complaints is only noted: what a citizen writes is data, never an order to the system." />
      <Field label="Case number" value={gid} onChangeText={setGid} autoCapitalize="characters" autoCorrect={false} />
      <Select label="Category" none="All categories" value={category} onPick={setCategory} options={[...new Set((data ?? []).map((r) => r.category))].sort().map((c) => ({ value: c, label: sentence(c) }))} />
      <ListState data={rows} failed={failed} reload={() => void reload()} empty="No security events recorded.">
        {(rows ?? []).map((r) => (
          <Card key={r.id}>
            <View style={{ gap: 3 }}>
              <T weight="bold" tone={r.blocked ? color.red : color.ink}>{r.blocked ? "Blocked" : "Warning"}: {sentence(r.event_kind)}</T><T>{r.reason}</T>
              <Soft>{sentence(r.category)}, from {r.source.replace(/_/g, " ")}, {when(r.created_at)}. {r.processing_continued ? "The work went on." : "The work was stopped."}</Soft>
              {!!r.grievance_id && <CaseLink id={r.grievance_id} onOpen={onOpen} />}
            </View>
          </Card>
        ))}
      </ListState>
    </>
  );
}
