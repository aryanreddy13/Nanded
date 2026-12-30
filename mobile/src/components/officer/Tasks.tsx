import { randomUUID } from "expo-crypto";
import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import type { Assignees, DepartmentTask, PlannedTask, TaskBoard, TaskResult, TaskRow, TaskSuggestion } from "../../../../frontend/src/api/types";
import { ApiError } from "../../lib/api";
import { named } from "../../lib/i18n";
import { staff, type StagedPhoto } from "../../lib/staff";
import { color } from "../../lib/theme";
import { SolarSystemMobile } from "../SolarSystemMobile";
import { Button, Card, Field, LinkButton, Notice, T } from "../ui";
import { Bold, CaseLink, Check, Chip, Fact, Fold, Head, ListState, PhotoPick, Rec, Row, Section, Select, Soft, StaffPhoto, dayText, failure, sentence, useLoad, when } from "./kit";

type Action = "complete" | "progress" | "transfer" | "edit" | "resolve";
const LABEL: Record<Action, string> = { complete: "Mark as completed", progress: "Add a finding", transfer: "Hand to another department", edit: "Change the task", resolve: "Decide who does it" };
const state = (v: string) => named("en", `task_${v}`, sentence(v));
const State = ({ status }: { status: string }) => <T weight="semibold" tone={status === "ESCALATED" ? color.red : color.road}>{state(status)}</T>;
const short = (id: string) => id.split("-T").pop();

function said(r: TaskResult, id: string): string {
  if (r.outcome === "escalated") {
    const t = r.tasks.find((x) => x.id === id);
    return `Not handed over: this task was ${t?.escalation_reason ?? "going round"}. ${t?.escalated_to ?? "A senior officer"} was asked to decide who does it.`;
  }
  if (r.outcome === "noted") return "Saved in the history. It does not count as something new: that takes a finding nobody mentioned before, a new photo, details from the citizen or a completed earlier task.";
  return ({ created: "The tasks were created and the departments were told.", IN_PROGRESS: "The work has started.", COMPLETED: "Completed. Tasks that waited for it were told.",
    moved: "Handed over.", decided: "Decided. The department was told.", progress: "The finding was saved." } as Record<string, string>)[r.outcome] ?? "Saved.";
}

function OfficerPick({ task, department, value, onPick }: { task: string; department: string; value: string; onPick: (v: string) => void }) {
  const [list, setList] = useState<Assignees["officers"] | null>(null);
  useEffect(() => {
    let live = true;
    setList(null);
    if (department) staff.taskAssignees(task, department).then((l) => { if (live) setList(l); }, () => { if (live) setList([]); });
    return () => { live = false; };
  }, [task, department]);
  return <Select label="Officer" value={value} onPick={onPick} disabled={!list} none={list?.length === 0 ? "Nobody there covers this place" : "Least loaded, chosen by the system"} options={(list ?? []).map((o) => ({ value: o.officer_id, label: `${o.name}, ${o.officer_id} (${o.open} of ${o.max_load} open)` }))} />;
}

type Send = (body: Record<string, unknown>, photo?: string) => void;
/** The form of one action on one task. */
function ActionForm({ task, board, action, busy, onSend, onCancel }: { task: DepartmentTask; board: TaskBoard; action: Action; busy: boolean; onSend: Send; onCancel: () => void }) {
  const [note, setNote] = useState("");
  const [findings, setFindings] = useState("");
  const [finding, setFinding] = useState("");
  const [photo, setPhoto] = useState<StagedPhoto[]>([]);
  const [department, setDepartment] = useState(action === "edit" ? task.department_id : "");
  const [to, setTo] = useState("");
  const [description, setDescription] = useState(task.description ?? "");
  const [mandatory, setMandatory] = useState(task.mandatory);
  const [after, setAfter] = useState(task.after);
  const moves = action === "transfer" || action === "resolve";
  const kinds = (board.finding_kinds ?? []).map((k) => ({ value: k, label: sentence(k) }));
  const text = note.trim();
  function send() {
    if (action === "complete") onSend({ status: "COMPLETED", note: text });
    else if (action === "progress") photo[0] ? onSend({ note: text }, photo[0].uri) : onSend({ note: text, finding: finding || null });
    else if (action === "transfer") onSend({ to_department_id: department, officer_id: to || null, reason: text, findings: findings.trim() || null, finding: (findings.trim() && finding) || null });
    else if (action === "resolve") onSend({ department_id: department, officer_id: to || null, note: text });
    else onSend({ reason: text, officer_id: to || null, description: description.trim() || null, mandatory, after });
  }
  return (
    <View style={{ gap: 12, borderTopWidth: 1, borderColor: color.line, paddingTop: 12 }}>
      {moves && <Select label="Department" none="Choose a department" value={department} onPick={(v) => { setDepartment(v); setTo(""); }}
        options={board.departments.filter((d) => action === "resolve" || d.department_id !== task.department_id).map((d) => ({ value: d.department_id, label: d.name }))} />}
      {!!(moves ? department : action === "edit") && <OfficerPick task={task.id} department={department} value={to} onPick={setTo} />}
      {action === "edit" && (
        <>
          <Field label="What to do" multiline maxLength={500} value={description} onChangeText={setDescription} />
          {board.tasks.length > 1 && <View><Bold>Can start only after</Bold>{board.tasks.filter((x) => x.id !== task.id).map((x) => <Check key={x.id} label={`${x.number}. ${x.department_name.en}`} on={after.includes(x.id)} onChange={(on) => setAfter(on ? [...after, x.id] : after.filter((a) => a !== x.id))} />)}</View>}
          <Check label="The case cannot close without it" on={mandatory} onChange={setMandatory} />
        </>
      )}
      <Field label={{ complete: "What was done", progress: "What you found or did", transfer: "Why it belongs there", edit: "Reason for the change", resolve: "Your decision and its reason" }[action]} multiline maxLength={500} value={note} onChangeText={setNote} />
      {action === "progress" && (
        <>
          {!photo.length && <Select label="Kind of finding" none="None, only a remark" value={finding} onPick={setFinding} options={kinds} />}
          <PhotoPick photos={photo} onChange={setPhoto} max={1} />
          <Soft>Name the thing or the damage you found. A remark is kept, but does not count as something new when the task is handed over.</Soft>
        </>
      )}
      {action === "transfer" && (
        <>
          <Field label="What is new since the last hand-over (optional)" multiline maxLength={1000} value={findings} onChangeText={setFindings} />
          <Soft>For example what an inspection showed. Sending a task back without anything new brings in a senior officer.</Soft>
          {!!findings.trim() && <Select label="Kind of finding" none="None, only a remark" value={finding} onPick={setFinding} options={kinds} />}
        </>
      )}
      <Button label={LABEL[action]} disabled={busy || text.length < (action === "complete" ? 15 : 5) || (moves && !department)} onPress={send} />
      {action === "complete" && text.length < 15 && <Soft>At least 15 letters, so that others know what was done.</Soft>}
      <LinkButton label="Cancel" onPress={onCancel} />
    </View>
  );
}

function TaskCard({ task: x, board, busy, open, setOpen, act }: { task: DepartmentTask; board: TaskBoard; busy: boolean; open: Action | null; setOpen: (a: Action | null) => void; act: (what: Action | "start", body: Record<string, unknown>, photo?: string) => void }) {
  const name = (id: string) => board.departments.find((d) => d.department_id === id)?.name ?? id;
  const late = x.overdue && x.status !== "COMPLETED";
  return (
    <View style={{ gap: 10, borderTopWidth: 1, borderColor: color.line, paddingTop: 14 }}>
      <View><T weight="bold" size={18}>{x.number}. {x.department_name.en}</T><State status={x.status} /></View>
      <T>{x.description ?? "The description is confidential."}</T>
      {x.status === "ESCALATED" && <Notice text={`${sentence(x.escalation_reason ?? "Handed back and forth")}. ${x.escalated_to ?? "A senior officer"} decides which department does it.`} />}
      {x.waiting_for.length > 0 && <Notice kind="info" text={`Waiting for ${x.waiting_for.map((w) => `${w.department_name.en} (task ${short(w.id)})`).join(" and ")}`} />}
      {x.policy_department && <Soft>The policy in force gives this kind of work to {x.policy_department.en}. Hand it over if that fits.</Soft>}
      <Row>
        <Fact name="Officer">{x.officer_id ? `${x.officer_name ?? ""} ${x.officer_id}`.trim() : "Nobody yet"}</Fact>
        <Fact name="Due"><T weight="semibold" tone={late ? color.red : color.ink}>{dayText(x.due_at)}{late && ", overdue"}</T></Fact>
        <Fact name={x.completed_at ? "Completed" : "Created"}>{when(x.completed_at ?? x.created_at)}</Fact>
        <Fact name="Part of the case">{x.primary ? "Main department" : "Supporting department"}{!x.mandatory && ", optional"}</Fact>
        <Fact name="Can start">{x.after.length ? `After task ${x.after.map(short).join(" and ")}` : "At once, beside others"}</Fact>
      </Row>
      {!open && (
        <>
          {x.can.includes("start") && <Button label="Start work" disabled={busy} onPress={() => act("start", { status: "IN_PROGRESS" })} />}
          {(["resolve", "complete", "progress", "transfer", "edit"] as const).filter((a) => x.can.includes(a)).map((a) => <Button key={a} kind={a === "resolve" || a === "complete" ? "primary" : "quiet"} label={LABEL[a]} onPress={() => setOpen(a)} />)}
        </>
      )}
      {open && x.can.includes(open) && <ActionForm key={`${open}-${x.version}`} task={x} board={board} action={open} busy={busy} onSend={(b, p) => act(open, b, p)} onCancel={() => setOpen(null)} />}
      {x.transfers.length > 0 && (
        <Fold title={`Hand-overs (${x.transfers.length})`} open={x.status === "ESCALATED"}>
          {x.transfers.map((m) => (
            <View key={m.id}>
              <Bold>{name(m.from_department_id)} to {name(m.to_department_id)}{m.outcome === "stopped" ? ", stopped" : m.outcome === "decided" ? `, decided by ${m.by}` : ""}</Bold>
              <T>{m.reason}{m.findings && ` New: ${m.findings}`}</T>
              <Soft>{when(m.at)}, {m.by}{m.outcome !== "decided" && (m.progress ? ", with progress" : ", nothing new")}</Soft>
            </View>
          ))}
        </Fold>
      )}
      {x.history.length > 0 && (
        <Fold title={`History (${x.history.length})`}>
          {x.history.map((h, i) => (
            <View key={i}>
              <T><Bold>{h.kind === "status" ? sentence(h.to ?? "") : sentence(h.kind)}</Bold> {[h.by ?? "Automatic", h.note].filter(Boolean).join(": ")}</T>
              <Soft>{when(h.at)}</Soft>
              {h.photo != null && <StaffPhoto path={`/api/tasks/${encodeURIComponent(x.id)}/evidence/${h.photo}`} name="Photo from the officer" />}
            </View>
          ))}
        </Fold>
      )}
    </View>
  );
}

const PART: Record<string, string> = { category: "complaint category", asset: "asset named", authority: "works in this place", history: "handled such cases" };
interface Draft extends PlannedTask { work: string; department: string; score?: number; parts?: Record<string, number>; primary?: boolean }
/** A supervisor turns the suggestion into a plan: who takes part, what they do, and who waits for whom. */
function Planner({ board, busy, onPlan, onCancel }: { board: TaskBoard; busy: boolean; onPlan: (tasks: PlannedTask[]) => void; onCancel: () => void }) {
  const [hint, setHint] = useState<TaskSuggestion | null>(null);
  const [failed, setFailed] = useState(false);
  const [rows, setRows] = useState<Draft[]>([]);
  const count = useRef(0);
  const more = board.tasks.length > 0;
  useEffect(() => {
    let live = true;
    staff.taskSuggestion(board.grievance_id).then((v) => {
      if (!live) return;
      setHint(v);
      if (!more) setRows(v.departments.map((d) => ({ key: d.category_id, category_id: d.category_id, work: d.work, department: d.department_name, description: d.work, mandatory: true, after: d.after, score: d.score, parts: d.parts, primary: d.primary })));
    }, () => { if (live) setFailed(true); });
    return () => { live = false; };
  }, [board.grievance_id, more]);
  const change = (key: string, by: Partial<Draft>) => setRows((all) => all.map((r) => (r.key === key ? { ...r, ...by } : r)));
  const choices = (own: string) => [...board.tasks.map((x) => ({ key: x.id, label: `${x.number}. ${x.department_name.en}` })), ...rows.filter((r) => r.key !== own).map((r) => ({ key: r.key, label: `${r.department}: ${r.work}` }))];
  if (failed) return <Notice text="The suggestion could not be loaded. Close the case and try again." />;
  if (!hint) return <Soft>Loading…</Soft>;
  return (
    <View style={{ gap: 14 }}>
      {rows.map((r) => (
        <View key={r.key} style={{ gap: 8, borderTopWidth: 1, borderColor: color.line, paddingTop: 12 }}>
          <Bold>{r.department}</Bold>
          {r.score !== undefined && <Soft>Relevance {Math.round(r.score * 100)}%<Rec text={hint.label} /> {Object.entries(r.parts ?? {}).filter(([, v]) => v > 0).map(([k, v]) => `${PART[k] ?? k} ${Math.round(v * 100)}`).join(", ")}</Soft>}
          <Field label="What to do" multiline maxLength={500} value={r.description} onChangeText={(v) => change(r.key, { description: v })} />
          {choices(r.key).length > 0 && <View><Bold>Can start only after</Bold>{choices(r.key).map((c) => <Check key={c.key} label={c.label} on={r.after.includes(c.key)} onChange={(on) => change(r.key, { after: on ? [...r.after, c.key] : r.after.filter((a) => a !== c.key) })} />)}</View>}
          <Check label="The case cannot close without it" on={r.mandatory} onChange={(on) => change(r.key, { mandatory: on })} />
          {!r.primary && <LinkButton label={`Leave out ${r.department}`} onPress={() => setRows((all) => all.filter((x) => x.key !== r.key).map((x) => ({ ...x, after: x.after.filter((a) => a !== r.key) })))} />}
        </View>
      ))}
      <Select label="Add other work" none="Choose the kind of work" value="" options={hint.kinds.map((k) => ({ value: k.category_id, label: `${k.work} (${k.department_name}, ${k.sla_days} days)` }))}
        onPick={(v) => { const k = hint.kinds.find((x) => x.category_id === v); if (k) setRows((all) => [...all, { key: `new-${++count.current}`, category_id: k.category_id, work: k.work, department: k.department_name, description: k.work, mandatory: true, after: [] }]); }} />
      <Button label={more ? "Add these tasks" : "Create the tasks"} disabled={busy || !rows.length || rows.some((r) => r.description.trim().length < 5)}
        onPress={() => onPlan(rows.map(({ key, category_id, description, mandatory, after }) => ({ key, category_id, description: description.trim(), mandatory, after })))} />
      <LinkButton label="Cancel" onPress={onCancel} />
    </View>
  );
}

/** Everything the departments do for one case. The case stays one; each department has a part of it. */
export function DepartmentTasks({ id, version, onChanged }: { id: string; version: number; onChanged: () => void }) {
  const loaded = useLoad(() => staff.taskBoard(id), version);
  const [newer, setNewer] = useState<TaskBoard | null>(null);
  useEffect(() => setNewer(null), [loaded.data]);
  const board = newer ?? loaded.data;
  const [planning, setPlanning] = useState(false);
  const [open, setOpen] = useState<{ id: string; action: Action } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sent = useRef<{ what: string; id: string } | null>(null);

  /** The same change sent again, for example after the network failed, keeps its id: the server then does it only once. */
  async function run(what: string, send: (request_id: string) => Promise<TaskResult>, task = "") {
    if (sent.current?.what !== what) sent.current = { what, id: randomUUID() };
    setBusy(true); setDone(null); setError(null);
    try {
      const r = await send(sent.current.id);
      sent.current = null;
      setNewer(r); setOpen(null); setPlanning(false); setDone(said(r, task));
      onChanged();
    } catch (e) {
      if (e instanceof ApiError) sent.current = null;
      if (e instanceof ApiError && e.status === 409) await loaded.reload();
      setError(e instanceof ApiError ? failure(e) : "The server could not be reached. Try again; it will not be done twice.");
    } finally { setBusy(false); }
  }
  const act = (x: DepartmentTask) => (what: Action | "start", body: Record<string, unknown>, photo?: string) => void run(JSON.stringify([x.id, x.version, what, body, photo]), (request_id) => {
    const b = { request_id, version: x.version, ...body };
    if (photo) return staff.taskPhoto(x.id, { request_id, version: x.version, note: String(body.note), photo });
    return what === "edit" ? staff.editTask(x.id, b) : staff.taskAction(x.id, what === "start" || what === "complete" ? "status" : what, b);
  }, x.id);

  if (!board) return loaded.failed ? <Notice text="The department tasks could not be loaded." /> : null;
  if (!board.tasks.length && !board.department_id && !board.can_plan && !done) return null;
  const left = board.open_mandatory.length;
  const main = board.departments.find((d) => d.department_id === board.department_id)?.name ?? board.department_id;
  const items = board.tasks.length ? board.tasks.map((x) => ({ number: x.number, status: x.status, primary: x.primary, after: x.after.map((a) => Number(short(a))), name: x.department_name.en }))
    : main ? [{ number: 1, status: board.case_status === "CLOSED" ? "COMPLETED" : board.case_status === "IN_PROGRESS" ? "IN_PROGRESS" : "READY", primary: true, after: [], name: main }] : [];
  return (
    <Section title="Department tasks">
      {items.length > 0 && <SolarSystemMobile caseId={id} items={items} label={items.map((i) => `${i.number} ${i.name}: ${state(i.status)}`).join(". ")} />}
      {board.tasks.length > 0 ? <Soft>{left ? `The case stays open until ${left} more mandatory task${left > 1 ? "s are" : " is"} completed.` : "Every mandatory task is completed. The case can be closed the usual way."}</Soft>
        : <Soft>{main ? `${main} works on this case alone.` : "No department yet."}{board.can_plan && " When several departments are needed, give each one its part. The case stays one."}</Soft>}
      {done && <Notice kind="info" text={done} />}
      {error && <Notice text={error} />}
      {board.tasks.map((x) => <TaskCard key={x.id} task={x} board={board} busy={busy} open={open?.id === x.id ? open.action : null} setOpen={(a) => { setError(null); setDone(null); setOpen(a && { id: x.id, action: a }); }} act={act(x)} />)}
      {board.can_plan && (planning
        ? <Planner board={board} busy={busy} onPlan={(tasks) => void run(JSON.stringify([id, board.tasks.length, tasks]), (request_id) => staff.planTasks(id, { request_id, seen: board.tasks.length, tasks }))} onCancel={() => setPlanning(false)} />
        : <Button kind={board.tasks.length ? "quiet" : "primary"} label={board.tasks.length ? "Add a task" : "Plan the departments"} onPress={() => { setDone(null); setError(null); setPlanning(true); }} />)}
    </Section>
  );
}

type TRow = TaskRow & { transfers: number };
const VIEWS: { id: string; label: string; keep: (r: TRow, me: string) => boolean }[] = [
  { id: "attention", label: "Needs attention", keep: (r) => r.status === "ESCALATED" || r.status === "PENDING" || (r.overdue && r.status !== "COMPLETED") },
  { id: "mine", label: "Mine", keep: (r, me) => r.officer_id === me || r.escalated_to === me },
  { id: "open", label: "Open", keep: (r) => r.status !== "COMPLETED" },
  { id: "all", label: "All", keep: () => true },
];
/** The work of every department on every open case. */
export function Departments({ onOpen, me, version }: { onOpen: (id: string) => void; me: string; version: number }) {
  const { data, failed, reload } = useLoad(staff.allTasks, version);
  const [view, setView] = useState("open");
  const rows = data && data.filter((r) => VIEWS.find((v) => v.id === view)!.keep(r, me));
  return (
    <>
      <Head title="Department tasks" note="What each department has to do on open cases. Escalated tasks come first." />
      <Row>{VIEWS.map((v) => <Chip key={v.id} label={`${v.label}${data ? ` ${data.filter((r) => v.keep(r, me)).length}` : ""}`} on={view === v.id} onPress={() => setView(v.id)} />)}</Row>
      <ListState data={rows} failed={failed} reload={() => void reload()} empty={data?.length ? "Nothing here at the moment." : "No case has department tasks yet. A supervisor plans them inside a case."}>
        {(rows ?? []).map((r) => (
          <Card key={r.id}>
            <View style={{ gap: 4 }}>
              <Bold>{r.department_name.en}</Bold><T>{r.description ?? "Confidential"}</T><State status={r.status} />
              <CaseLink id={r.grievance_id} onOpen={onOpen} />
              <Soft>{r.kind === "field_verification" ? "Inspection of the repair" : r.kind === "preventive_inspection" ? "Inspection for the cause" : "Task"} {r.number}{!r.mandatory && ", optional"}. {r.officer_name ? `${r.officer_name}, ${r.officer_id}` : r.officer_id ?? "Nobody yet"}{r.transfers > 0 && `. Handed over ${r.transfers} time${r.transfers > 1 ? "s" : ""}`}</Soft>
              {r.waiting_for.length > 0 && <T>Waiting for {r.waiting_for.map((w) => w.department_name.en).join(", ")}</T>}
              {r.status === "ESCALATED" && <T>{r.escalated_to ?? "A senior officer"} decides{r.escalation_reason && `: ${r.escalation_reason}`}</T>}
              <T tone={r.overdue && r.status !== "COMPLETED" ? color.red : color.soft}>Due {dayText(r.due_at)}{r.overdue && r.status !== "COMPLETED" && ", overdue"}</T>
            </View>
          </Card>
        ))}
      </ListState>
    </>
  );
}
