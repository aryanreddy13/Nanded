import { useEffect, useState } from "react";
import { View } from "react-native";
import type { CaseFcaw, ClosureResult, CopilotReply, FcawResult, GrievanceDetail } from "../../../../frontend/src/api/types";
import { officer } from "../../lib/officer";
import { staff, type StagedPhoto } from "../../lib/staff";
import { color } from "../../lib/theme";
import { whereAmI } from "../../lib/where";
import { DeadlineList } from "../Deadlines";
import { Road } from "../Road";
import { Button, Card, Field, Notice, T } from "../ui";
import { Bar, Bold, Fact, Fold, PhotoPick, Priority, Rec, Row, Section, Select, Soft, StaffPhoto, actorName, failure, openUrl, sentence, statusName, useLoad, when } from "./kit";
import { DepartmentTasks } from "./Tasks";
import { VerificationPanel } from "./Verification";

const ACTIVE = ["ASSIGNED", "IN_PROGRESS", "REOPENED"];
const ASSIGNABLE = [...ACTIVE, "SUBMITTED", "HUMAN_REVIEW"];

/** Choose who takes a case, and its category when it has none. The server checks the choice again. */
export function AssignForm({ id, category, current, action, disabled, onAssign }: { id: string; category: string | null; current?: string | null; action: string; disabled?: boolean; onAssign: (officer: string, category?: string) => void }) {
  const cats = useLoad(() => (category ? Promise.resolve([]) : staff.categories()));
  const [picked, setPicked] = useState("");
  const [who, setWho] = useState<Awaited<ReturnType<typeof staff.assignees>> | null>(null);
  const [to, setTo] = useState("");
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    if (!category && !picked) return;
    let live = true;
    setFailed(false);
    staff.assignees(id, picked || undefined).then((a) => {
      if (!live) return;
      const officers = a.officers.filter((o) => o.officer_id !== current);
      setWho({ ...a, officers });
      setTo(officers[0]?.officer_id ?? "");
    }, () => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [id, category, picked, current]);
  return (
    <View style={{ gap: 12 }}>
      {!category && <Select label="Category" none="Choose a category" value={picked} onPick={setPicked} options={(cats.data ?? []).map((c) => ({ value: c.category_id, label: `${c.category} / ${c.subcategory}` }))} />}
      {!!who?.officers.length && <Select label="Officer" none="Choose an officer" value={to} onPick={setTo} options={who.officers.map((o) => ({ value: o.officer_id, label: `${o.name}, ${o.officer_id} (${o.open} of ${o.max_load} open)` }))} />}
      {who && !who.covered && who.officers.length > 0 && <Soft>No officer covers this taluka, so you can choose anyone qualified in the department.</Soft>}
      {who?.officers.length === 0 && <Soft>No other officer can take this case.</Soft>}
      {(failed || cats.failed) && <Notice text="The officers could not be loaded. Close this and try again." />}
      <Button label={action} disabled={disabled || !to} onPress={() => onAssign(to, picked || undefined)} />
    </View>
  );
}

/** The officers' own words and photos about what was done, so that nobody verifies a closure unseen. */
export function ClosureReports({ id, version = 0, latest }: { id: string; version?: number; latest?: boolean }) {
  const { data, failed } = useLoad(() => staff.closureReports(id), version);
  if (!data) return failed ? <Soft>The officer's report could not be loaded.</Soft> : null;
  return (
    <>
      {(latest ? data.reports.slice(0, 1) : data.reports).map((r) => (
        <Section key={r.id} title="Closure report">
          <Soft>{r.officer_id}, {when(r.at)}</Soft>
          <T>{r.action_text}</T>
          {r.files.length === 0 && <Soft>No photos were added.</Soft>}
          {r.files.map((f) => <StaffPhoto key={f.id} path={`/api/grievances/${encodeURIComponent(id)}/evidence/${f.id}`} name="Photo from the officer"
            note={[f.taken_at ? `taken ${when(f.taken_at)}` : "no time given", !f.has_location ? "no location given" : f.lat != null && f.lon != null ? `at ${f.lat.toFixed(5)}, ${f.lon.toFixed(5)}` : "location given"].join(", ")} />)}
        </Section>
      ))}
    </>
  );
}

function closureMessage(r: ClosureResult): string {
  if (r.outcome === "provisionally_closed") return "Provisionally closed. The citizen can now confirm or dispute it.";
  const flags = r.red_flags.map((f) => f.replace(/_/g, " ")).join(", ");
  const seen = r.photo_check?.still_shows;
  return `Sent to a senior officer to verify (${r.rule_id})${flags ? `: ${flags}` : ""}.${seen ? ` The photo still looks like "${seen}" (${Math.round((r.photo_check?.confidence ?? 0) * 100)}%, recommendation).` : ""}`;
}

/** Assignment, work order and closure report for one case. The server checks every rule again. */
function CaseActions({ g, version, onChanged }: { g: GrievanceDetail; version: number; onChanged: () => void }) {
  const me = officer.get();
  const active = ACTIVE.includes(g.status), mine = me?.officer_id === g.officer_id;
  const canAssign = (me?.level ?? 0) >= 2 && ASSIGNABLE.includes(g.status);
  const people = useLoad(() => (active ? staff.workload() : Promise.resolve([])), version);
  const reports = useLoad(() => (active && mine ? staff.closureReports(g.grievance_id) : Promise.resolve(null)), version);
  const [to, setTo] = useState(g.officer_id ?? "");
  const [instructions, setInstructions] = useState("");
  const [action, setAction] = useState("");
  const [photos, setPhotos] = useState<StagedPhoto[]>([]);
  const [place, setPlace] = useState<{ lat: number; lon: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function run(act: () => Promise<string>) {
    setBusy(true); setDone(null); setError(null);
    try { setDone(await act()); onChanged(); } catch (e) { setError(failure(e)); } finally { setBusy(false); }
  }
  if (!active && !canAssign && !done) return null;
  return (
    <>
      {done && <Notice kind="info" text={done} />}
      {error && <Notice text={error} />}
      {active && !mine && <Soft>{g.officer_id ? `Only ${g.officer_id}, the assigned officer, can report the closure.` : "Assign an officer before the closure can be reported."}</Soft>}
      {active && mine && (reports.data?.waiting ? <Notice kind="info" text="Your closure report is waiting for a senior officer. You can send another only after they decide." /> : (
        <Section title="Closure report">
          <Field label="What was done" multiline maxLength={2000} value={action} onChangeText={setAction} />
          {g.evidence_mode === "before_after" && <Bold>This category needs a photo from before the work and one from after. The citizen's photo counts as the one from before.</Bold>}
          {g.evidence_mode === "officer_note" && <Bold>This category needs a clear work note. Photos are optional.</Bold>}
          <PhotoPick photos={photos} onChange={setPhotos} staged />
          <Button kind="quiet" icon="location-outline" label={place ? "Location added" : "Add my location"} onPress={() => void whereAmI(true).then((p) => { if (p) setPlace({ lat: p.lat, lon: p.lon }); else setError("Location not available. You can submit without it."); })} />
          <Button label="Submit closure report" disabled={busy || action.trim().length < 5} onPress={() => void run(async () => {
            const said = closureMessage(await staff.closureReport(g.grievance_id, { officer_id: g.officer_id!, action_text: action.trim(), photos, lat: place?.lat, lon: place?.lon }));
            setAction(""); setPhotos([]); setPlace(null);
            return said;
          })} />
        </Section>
      ))}
      {canAssign && (
        <Section title={g.officer_id ? "Give it to another officer" : "Assign an officer"}>
          <AssignForm id={g.grievance_id} category={g.category_id} current={g.officer_id} disabled={busy} action={g.officer_id ? "Reassign" : "Assign"}
            onAssign={(o, c) => void run(async () => { await staff.assign(g.grievance_id, { officer_id: o, category_id: c }); setTo(o); return `Assigned to ${o}.`; })} />
        </Section>
      )}
      {active && (
        <Section title="Work order">
          <Select label="Work order for" none="Choose an officer" value={to} onPick={setTo} options={(people.data ?? []).filter((p) => p.department_id === g.department_id).map((p) => ({ value: p.officer_id, label: `${p.name}, ${p.officer_id} (${p.open} of ${p.max_load} open)` }))} />
          <Field label="Instructions" multiline maxLength={2000} value={instructions} onChangeText={setInstructions} />
          <Button label="Issue work order" disabled={busy || !to || !instructions.trim()} onPress={() => void run(async () => {
            const r = await staff.workOrder({ grievance_id: g.grievance_id, officer_id: to, instructions: instructions.trim() });
            setInstructions("");
            return `Work order ${r.work_order_id} sent to ${to}.`;
          })} />
        </Section>
      )}
    </>
  );
}

/** How a score was reached, one bar for each part. */
export function Fcaw({ title, result }: { title: string; result: FcawResult | null | undefined }) {
  if (!result) return null;
  const rows = Object.entries(result.contributions).sort((a, b) => b[1] - a[1]);
  const max = Math.max(0.0001, ...rows.map(([, v]) => v));
  return (
    <Fold title={`${title} ${result.score.toFixed(2)}, ${result.tier.toLowerCase()} (${result.label})`} open={!!result.policy_overrides?.length}>
      {(result.policy_overrides ?? []).map((o) => <T key={o} tone={color.red}>{o}</T>)}
      {rows.map(([k, v]) => <View key={k} style={{ gap: 3 }}><T size={15}>{sentence(k)} {v.toFixed(2)}</T><Bar part={v / max} /></View>)}
      {!!result.withheld_signals && <Soft>{result.withheld_signals} internal signal withheld (scrutiny level only)</Soft>}
    </Fold>
  );
}

const CHANNEL: Record<string, string> = { whatsapp: "WhatsApp", sms: "SMS", ivr: "Call", email: "Email", webhook: "Webhook" };
const scores = (f: CaseFcaw | null) => f && (f.priority || f.delay_risk || f.routing_confidence || f.closure_risk);

/** One case, with everything the website shows an officer. */
export function CaseView({ id, version, onChanged }: { id: string; version: number; onChanged: () => void }) {
  const { data: g, failed, reload } = useLoad(() => staff.grievance(id), version);
  const photos = useLoad(() => staff.casePhotos(id));
  const f = useLoad(() => staff.fcaw(id), version);
  const why = useLoad(() => staff.why(id));
  const past = useLoad(() => staff.precedents(id));
  const messages = useLoad(() => staff.messages(id), version);
  const logs = useLoad(() => staff.auditLogs(200).then((all) => all.filter((e) => e.record.record_id === id)), version);
  const trace = useLoad(() => staff.trace(id));
  const [reply, setReply] = useState<CopilotReply | null>(null);
  const [text, setText] = useState("");
  const [error, setError] = useState<string | null>(null);

  if (!g) return failed ? <><Notice text={`${id} could not be loaded.`} /><Button kind="quiet" icon="refresh" label="Try again" onPress={() => void reload()} /></> : <Soft>Loading…</Soft>;
  return (
    <>
      <T size={20}>{g.description}</T>
      {photos.failed && <Soft>The citizen's photos could not be loaded.</Soft>}
      {photos.data?.length === 0 && <Soft>No photo is stored with this complaint.</Soft>}
      {photos.data?.map((p, i) => <StaffPhoto key={p.id} path={`/api/grievances/${encodeURIComponent(id)}/photos/${encodeURIComponent(p.id)}`} name={`Photo ${i + 1} from the citizen`}
        note={[p.captured_at && `taken ${when(p.captured_at)}`, p.lat != null && p.lon != null && `at ${p.lat.toFixed(5)}, ${p.lon.toFixed(5)}`].filter(Boolean).join(", ")} />)}
      <Card>
        <Row>
          <Fact name="Status">{statusName(g.status)}</Fact>
          <Fact name={g.deadlines?.rework.length ? "Original deadline" : "Due"}>{when(g.due_at)}</Fact>
          <Fact name="Priority (recommendation)"><Priority level={g.priority} score={g.priority_score?.value} /></Fact>
          <Fact name="Officer">{g.officer_id ?? "Not assigned"}</Fact>
          <Fact name="Department">{g.department_name ? `${g.department_name.en} (${g.department_id})` : g.department_id ?? "Not set"}</Fact>
          <Fact name="Taluka">{g.taluka ?? "Not set"}</Fact>
          <Fact name="Policy">V{g.policy_version ?? 1}</Fact>
        </Row>
      </Card>
      {!!g.deadlines?.rework.length && <DeadlineList data={g.deadlines} lang="en" />}
      {(!!g.answers?.length || !!g.questions?.length) && (
        <Section title="What the policy asks">
          {g.answers?.map((a) => <View key={a.field}><Soft>{a.question}</Soft><Bold>{a.answer}{!a.current && " (given under an earlier policy)"}</Bold></View>)}
          {g.questions?.map((q) => <View key={q.id}><Soft>{q.prompt.en}</Soft><T>Waiting for the citizen</T></View>)}
        </Section>
      )}
      <Road status={g.status} lang="en" />
      <VerificationPanel id={id} version={version} onChanged={onChanged} />
      <DepartmentTasks id={id} version={version} onChanged={onChanged} />
      <CaseActions g={g} version={version} onChanged={onChanged} />
      <ClosureReports id={id} version={version} />
      {scores(f.data) && (
        <Section title="How the scores were reached">
          <Fcaw title="Priority" result={f.data!.priority} /><Fcaw title="Delay risk" result={f.data!.delay_risk} />
          <Fcaw title="Routing confidence" result={f.data!.routing_confidence} /><Fcaw title="Closure risk" result={f.data!.closure_risk} />
        </Section>
      )}
      {why.data && <Section title="Why this department"><T>{why.data.routed_because}<Rec text={why.data.label} /></T><Soft>Expected between {why.data.eta_range[0]} and {why.data.eta_range[1]}</Soft></Section>}
      {!!past.data?.length && (
        <Section title="Similar past cases">
          <Soft>Recommendation</Soft>
          {past.data.map((p) => <View key={p.id}><Bold>{p.complaint}</Bold>{!!p.resolution && <T>{p.resolution}</T>}<Soft>{[`${Math.round(p.similarity * 100)}% similar`, p.id, p.taluka, p.outcome, p.resolution_days != null && `${p.resolution_days} days`, p.citizen_feedback && `citizen: ${p.citizen_feedback.toLowerCase()}`].filter(Boolean).join(", ")}</Soft></View>)}
        </Section>
      )}
      <Section title="Reply to the citizen">
        <Button kind="quiet" label="Draft reply in citizen's language" onPress={() => { setError(null); staff.copilotReply(id).then((r) => { setReply(r); setText(r.draft_text); }, (e) => setError(failure(e))); }} />
        {error && <Notice text={error} />}
        {reply && <><Soft>Language: {reply.language}. Nothing is sent until you send it.<Rec text={reply.label} /></Soft><Field label="Reply" multiline value={text} onChangeText={setText} /></>}
      </Section>
      {g.history.length > 0 && <Section title="History">{g.history.map((h, i) => <View key={i}><T><Bold>{statusName(h.to)}</Bold> {[actorName(h.actor), h.note].filter(Boolean).join(": ")}</T><Soft>{when(h.at)}</Soft></View>)}</Section>}
      {!!messages.data?.length && (
        <Card>
          <Fold title={`Updates and work orders sent (${messages.data.length})`}>
            <Soft>Demo channels: recorded here, never sent to a real address.</Soft>
            {messages.data.map((m) => <View key={m.id}><Soft>{when(m.at)}, {CHANNEL[m.channel] ?? sentence(m.channel)} to {m.to}{m.delivered ? ", delivered (mock)" : m.failed ? `, delivery failed${m.last_error ? `: ${m.last_error}` : ""}` : ", pending"}</Soft><T>{m.body}</T></View>)}
          </Fold>
        </Card>
      )}
      {!!logs.data?.length && <Card><Fold title={`Audit ledger (${logs.data.length} entries)`}>{logs.data.map((e) => <T key={e.seq} size={15}><T size={15} tone={color.soft}>#{e.seq} </T>{actorName(e.record.actor)} {[e.record.tool, e.record.decision, e.record.policy_rule].filter(Boolean).join(", ")}</T>)}</Fold></Card>}
      {trace.data?.url?.startsWith("http") && <Button kind="quiet" label="Open the agent trace in Langfuse" onPress={() => openUrl(trace.data!.url!)} />}
    </>
  );
}
