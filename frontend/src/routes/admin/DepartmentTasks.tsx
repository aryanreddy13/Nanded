import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, type Assignees, type DepartmentTask, type PlannedTask, type TaskBoard, type TaskResult } from "../../api/client";
import { SolarSystem, TaskState } from "../../components/SolarSystem";
import { newId } from "../../utils/newId";
import { dueText } from "./Departments";
import { TaskPlanner } from "./TaskPlanner";
import { sentence } from "./ui";

type Action = "complete" | "progress" | "transfer" | "edit" | "resolve";
const LABEL: Record<Action, string> = { complete: "Mark as completed", progress: "Add a finding", transfer: "Hand to another department", edit: "Change the task", resolve: "Decide who does it" };
const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

function said(r: TaskResult, id: string): string {
  if (r.outcome === "escalated") {
    const t = r.tasks.find((x) => x.id === id);
    return `Not handed over: this task was ${t?.escalation_reason ?? "going round"}. ${t?.escalated_to ?? "A senior officer"} was asked to decide who does it.`;
  }
  if (r.outcome === "noted") return "Saved in the history. It does not count as something new: that takes a finding nobody mentioned before, a new photo, details from the citizen or a completed earlier task.";
  return ({ created: "The tasks were created and the departments were told.", IN_PROGRESS: "The work has started.", COMPLETED: "Completed. Tasks that waited for it were told.",
    moved: "Handed over.", decided: "Decided. The department was told.", progress: "The finding was saved." } as Record<string, string>)[r.outcome] ?? "Saved.";
}

function Officer({ task, department, value, onPick }: { task: string; department: string; value: string; onPick: (officer: string) => void }) {
  const [list, setList] = useState<Assignees["officers"] | null>(null);
  useEffect(() => {
    let live = true;
    setList(null);
    if (department) api.taskAssignees(task, department).then((l) => { if (live) setList(l); }).catch(() => { if (live) setList([]); });
    return () => { live = false; };
  }, [task, department]);
  return (
    <label className="block font-medium">Officer
      <select className="field mt-1" value={value} onChange={(e) => onPick(e.target.value)} disabled={!list}>
        <option value="">{list && list.length === 0 ? "Nobody there covers this place" : "Least loaded, chosen by the system"}</option>
        {list?.map((o) => <option key={o.officer_id} value={o.officer_id}>{o.name}, {o.officer_id} ({o.open} of {o.max_load} open)</option>)}
      </select>
    </label>
  );
}

/** What was found. Without a kind the text is only a remark, however long it is. */
function FindingKind({ kinds, value, none, onPick }: { kinds: string[]; value: string; none: string; onPick: (kind: string) => void }) {
  return (
    <label className="block font-medium">Kind of finding
      <select className="field mt-1" value={value} onChange={(e) => onPick(e.target.value)}>
        <option value="">{none}</option>
        {kinds.map((k) => <option key={k} value={k}>{sentence(k)}</option>)}
      </select>
    </label>
  );
}

function TaskPhoto({ task, photo }: { task: string; photo: number }) {
  const [url, setUrl] = useState<string | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let made: string | null = null, live = true;
    api.taskPhotoFile(task, photo).then((b) => { if (live) setUrl(made = URL.createObjectURL(b)); }, () => { if (live) setFailed(true); });
    return () => { live = false; if (made) URL.revokeObjectURL(made); };
  }, [task, photo]);
  if (failed) return <span className="block text-soft">This photo could not be loaded.</span>;
  return url && <a href={url} target="_blank" rel="noreferrer" className="mt-1 block w-fit overflow-hidden rounded-xl bg-road-tint"><img src={url} alt="Photo from the officer" className="max-h-48 object-contain" /></a>;
}

/** The form of one action on one task. */
function ActionForm({ task, board, action, busy, onSend, onCancel }: {
  task: DepartmentTask; board: TaskBoard; action: Action; busy: boolean; onSend: (body: Record<string, unknown>) => void; onCancel: () => void;
}) {
  const [note, setNote] = useState("");
  const [findings, setFindings] = useState("");
  const [finding, setFinding] = useState("");
  const [photo, setPhoto] = useState<File | null>(null);
  const [department, setDepartment] = useState(action === "edit" ? task.department_id : "");
  const [officer, setOfficer] = useState("");
  const [description, setDescription] = useState(task.description ?? "");
  const [mandatory, setMandatory] = useState(task.mandatory);
  const [after, setAfter] = useState(task.after);
  const moves = action === "transfer" || action === "resolve";
  const noteLabel = { complete: "What was done", progress: "What you found or did", transfer: "Why it belongs there", edit: "Reason for the change", resolve: "Your decision and its reason" }[action];
  const least = action === "complete" ? 15 : 5;

  function send() {
    const text = note.trim();
    if (action === "complete") onSend({ status: "COMPLETED", note: text });
    else if (action === "progress") onSend(photo ? { note: text, file: photo } : { note: text, finding: finding || null });
    else if (action === "transfer") onSend({ to_department_id: department, officer_id: officer || null, reason: text, findings: findings.trim() || null, finding: (findings.trim() && finding) || null });
    else if (action === "resolve") onSend({ department_id: department, officer_id: officer || null, note: text });
    else onSend({ reason: text, officer_id: officer || null, description: description.trim() || null, mandatory, after });
  }
  return (
    <form className="mt-4 space-y-3 rounded-xl bg-ground p-4" onSubmit={(e) => { e.preventDefault(); send(); }}>
      {moves && (
        <label className="block font-medium">Department
          <select className="field mt-1" value={department} onChange={(e) => { setDepartment(e.target.value); setOfficer(""); }}>
            <option value="">Choose a department</option>
            {board.departments.filter((d) => action === "resolve" || d.department_id !== task.department_id).map((d) => <option key={d.department_id} value={d.department_id}>{d.name}</option>)}
          </select>
        </label>
      )}
      {(moves ? department : action === "edit") && <Officer task={task.id} department={department} value={officer} onPick={setOfficer} />}
      {action === "edit" && (<>
        <label className="block font-medium">What to do<textarea className="field mt-1" rows={2} maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} /></label>
        {board.tasks.length > 1 && (
          <fieldset><legend className="font-medium">Can start only after</legend>
            {board.tasks.filter((x) => x.id !== task.id).map((x) => (
              <label key={x.id} className="flex items-start gap-2 py-1.5"><input type="checkbox" className="mt-1 size-4 shrink-0" checked={after.includes(x.id)}
                onChange={(e) => setAfter(e.target.checked ? [...after, x.id] : after.filter((a) => a !== x.id))} />{x.number}. {x.department_name.en}</label>
            ))}
          </fieldset>
        )}
        <label className="flex items-start gap-2 py-1.5"><input type="checkbox" className="mt-1 size-4 shrink-0" checked={mandatory} onChange={(e) => setMandatory(e.target.checked)} />The case cannot close without it</label>
      </>)}
      <label className="block font-medium">{noteLabel}<textarea className="field mt-1" rows={2} maxLength={500} value={note} onChange={(e) => setNote(e.target.value)} /></label>
      {action === "progress" && (<>
        {!photo && <FindingKind kinds={board.finding_kinds ?? []} value={finding} none="None, only a remark" onPick={setFinding} />}
        <label className="block font-medium">Photo from the spot (optional)
          <input type="file" accept="image/jpeg,image/png,image/webp" className="field mt-1" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
        </label>
        <p className="text-xs text-soft">Name the thing or the damage you found. A remark is kept, but does not count as something new when the task is handed over.</p>
      </>)}
      {action === "transfer" && (<>
        <label className="block font-medium">What is new since the last hand-over (optional)
          <textarea className="field mt-1" rows={2} maxLength={1000} value={findings} onChange={(e) => setFindings(e.target.value)} />
          <span className="mt-1 block text-xs font-normal text-soft">For example what an inspection showed. Sending a task back without anything new brings in a senior officer.</span>
        </label>
        {findings.trim() && <FindingKind kinds={board.finding_kinds ?? []} value={finding} none="None, only a remark" onPick={setFinding} />}
      </>)}
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn btn-primary" disabled={busy || note.trim().length < least || (moves && !department)}>{LABEL[action]}</button>
        <button type="button" className="btn btn-quiet" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function TaskCard({ task: x, board, busy, open, setOpen, act }: {
  task: DepartmentTask; board: TaskBoard; busy: boolean; open: Action | null; setOpen: (a: Action | null) => void; act: (what: Action | "start", body: Record<string, unknown>) => void;
}) {
  const name = (id: string) => board.departments.find((d) => d.department_id === id)?.name ?? id;
  const late = x.overdue && x.status !== "COMPLETED";
  return (
    <li id={x.id} className={`rounded-2xl bg-white p-5 ${x.status === "ESCALATED" ? "shadow-[inset_0_0_0_3px_var(--color-red-600)]" : "shadow-[inset_0_0_0_1px_var(--color-line)]"}`}>
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <h4 className="text-base font-bold">{x.number}. {x.department_name.en}</h4>
        <TaskState status={x.status} lang="en" />
      </div>
      <p className="mt-1 break-words">{x.description ?? "The description is confidential."}</p>
      {x.status === "ESCALATED" && (
        <p className="mt-3 rounded-xl bg-red-tint p-3 font-medium text-[#8f1c13]">{sentence(x.escalation_reason ?? "Handed back and forth")}. {x.escalated_to ?? "A senior officer"} decides which department does it.</p>
      )}
      {x.waiting_for.length > 0 && <p className="mt-3 rounded-xl bg-marigold-tint p-3 font-medium">Waiting for {x.waiting_for.map((w) => `${w.department_name.en} (task ${w.id.split("-T").pop()})`).join(" and ")}</p>}
      {x.policy_department && <p className="mt-3 text-soft">The policy in force gives this kind of work to {x.policy_department.en}. Hand it over if that fits.</p>}
      <dl className="mt-4 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-3">
        {([
          ["Officer", x.officer_id ? `${x.officer_name ?? ""} ${x.officer_id}`.trim() : "Nobody yet"],
          ["Due", <span key="d" className={late ? "font-semibold text-red-600" : ""}>{dueText(x.due_at)}{late && ", overdue"}</span>],
          [x.completed_at ? "Completed" : "Created", when(x.completed_at ?? x.created_at)],
          ["Part of the case", `${x.primary ? "Main department" : "Supporting department"}${x.mandatory ? "" : ", optional"}`],
          ["Can start", x.after.length ? `After task ${x.after.map((a) => a.split("-T").pop()).join(" and ")}` : "At once, beside others"],
          ["Task ID", x.id],
        ] as const).map(([k, v]) => <div key={k} className="min-w-0"><dt className="text-xs text-soft">{k}</dt><dd className="font-medium break-words">{v}</dd></div>)}
      </dl>
      {x.can.length > 0 && !open && (
        <div className="mt-4 flex flex-wrap gap-2">
          {x.can.includes("start") && <button type="button" className="btn btn-primary btn-sm" disabled={busy} onClick={() => act("start", { status: "IN_PROGRESS" })}>Start work</button>}
          {(["resolve", "complete", "progress", "transfer", "edit"] as const).filter((a) => x.can.includes(a)).map((a, i) => (
            <button key={a} type="button" className={`btn btn-sm ${a === "resolve" || (a === "complete" && i === 0) ? "btn-primary" : "btn-quiet"}`} onClick={() => setOpen(a)}>{LABEL[a]}</button>
          ))}
        </div>
      )}
      {open && x.can.includes(open) && <ActionForm key={`${open}-${x.version}`} task={x} board={board} action={open} busy={busy} onSend={(b) => act(open, b)} onCancel={() => setOpen(null)} />}
      {x.transfers.length > 0 && (
        <details className="mt-4" open={x.status === "ESCALATED"}>
          <summary className="cursor-pointer font-semibold">Hand-overs ({x.transfers.length})</summary>
          <ol className="mt-2 space-y-2">
            {x.transfers.map((m) => (
              <li key={m.id} className="border-l-4 border-line pl-3">
                <strong className="font-semibold">{name(m.from_department_id)} to {name(m.to_department_id)}</strong>
                {m.outcome === "stopped" && <span className="font-semibold text-red-600"> stopped</span>}{m.outcome === "decided" && <span className="font-semibold"> decided by {m.by}</span>}
                <span className="block break-words">{m.reason}{m.findings && ` New: ${m.findings}`}</span>
                <span className="block text-xs text-soft">{when(m.at)}, {m.by}{m.outcome !== "decided" && (m.progress ? ", with progress" : ", nothing new")}</span>
              </li>
            ))}
          </ol>
        </details>
      )}
      {x.history.length > 0 && (
        <details className="mt-3">
          <summary className="cursor-pointer font-semibold">History ({x.history.length})</summary>
          <ol className="mt-2 space-y-2">
            {x.history.map((h, i) => (
              <li key={i} className="grid gap-x-4 sm:grid-cols-[8rem_1fr]"><span className="text-xs text-soft">{when(h.at)}</span>
                <span className="break-words"><strong className="font-semibold">{h.kind === "status" ? sentence(h.to ?? "") : sentence(h.kind)}</strong> <span className="text-soft">{[h.by ?? "Automatic", h.note].filter(Boolean).join(": ")}</span>{h.photo != null && <TaskPhoto task={x.id} photo={h.photo} />}</span></li>
            ))}
          </ol>
        </details>
      )}
    </li>
  );
}

/** Everything the departments do for one case. The case stays one; each department has a part of it. Only a supervisor gets the solar system. */
export function DepartmentTasks({ id, version = 0, supervisor = false, onChanged }: { id: string; version?: number; supervisor?: boolean; onChanged: () => void }) {
  const [board, setBoard] = useState<TaskBoard | null>(null);
  const [failed, setFailed] = useState(false);
  const [planning, setPlanning] = useState(false);
  const [open, setOpen] = useState<{ id: string; action: Action } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const sent = useRef<{ what: string; id: string } | null>(null);

  const load = useCallback(() => api.taskBoard(id).then((b) => { setBoard(b); setFailed(false); }).catch(() => setFailed(true)), [id]);
  useEffect(() => { void load(); }, [load, version]);

  /** The same change sent again, for example after the network failed, keeps its id: the server then does it only once. */
  async function run(what: string, send: (request_id: string) => Promise<TaskResult>, task = "") {
    if (sent.current?.what !== what) sent.current = { what, id: newId() };
    setBusy(true); setDone(null); setError(null);
    try {
      const r = await send(sent.current.id);
      sent.current = null;
      setBoard(r); setOpen(null); setPlanning(false); setDone(said(r, task));
      onChanged();
    } catch (e) {
      if (e instanceof ApiError) sent.current = null;
      if (e instanceof ApiError && e.status === 409) await load();
      setError(e instanceof ApiError ? sentence(e.message) : "The server could not be reached. Try again; it will not be done twice.");
    } finally { setBusy(false); }
  }
  const act = (x: DepartmentTask) => (what: Action | "start", body: Record<string, unknown>) => void run(JSON.stringify([x.id, x.version, what, body, body.file instanceof File && [body.file.name, body.file.size, body.file.lastModified]]), (request_id) => {
    const b = { request_id, version: x.version, ...body };
    if (body.file instanceof File) return api.taskPhoto(x.id, b as typeof b & { note: string; file: File });
    return what === "edit" ? api.editTask(x.id, b as typeof b & { reason: string }) : api.taskAction(x.id, what === "start" || what === "complete" ? "status" : what, b);
  }, x.id);
  const plan = (tasks: PlannedTask[]) => void run(JSON.stringify([id, board?.tasks.length, tasks]), (request_id) => api.planTasks(id, { request_id, seen: board?.tasks.length ?? 0, tasks }));

  if (failed) return <p role="alert" className="mt-8 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">The department tasks could not be loaded.</p>;
  if (!board || (!board.tasks.length && !(supervisor && board.department_id) && !board.can_plan && !done)) return null;
  const left = board.open_mandatory.length;
  const solarItems = board.tasks.length > 0
    ? board.tasks.map((x) => ({ number: x.number, status: x.status, primary: x.primary, after: x.after.map((a) => Number(a.split("-T").pop())), name: x.department_name.en, department_id: x.department_id, waiting: x.waiting_for.map((w) => w.department_name.en) }))
    : board.department_id
      ? [{ number: 1, status: board.case_status === "CLOSED" ? "COMPLETED" : board.case_status === "IN_PROGRESS" ? "IN_PROGRESS" : "READY", primary: true, after: [], name: board.departments.find((d) => d.department_id === board.department_id)?.name ?? board.department_id, department_id: board.department_id, waiting: [] }]
      : [];
  return (
    <section aria-label="Department tasks" className="mt-8 rounded-2xl bg-ground p-4 md:p-5">
      <h3 className="mb-3 text-base font-bold">Department tasks</h3>
      {board.tasks.length > 0 ? (<>
        <p className="mt-1 mb-4 text-soft">{left ? `The case stays open until ${left} more mandatory task${left > 1 ? "s are" : " is"} completed.` : "Every mandatory task is completed. The case can be closed the usual way."}</p>
        {supervisor && <SolarSystem caseId={id} lang="en" picked={open ? board.tasks.find((x) => x.id === open.id)?.number : null}
          onPick={(n) => document.getElementById(`${id}-T${n}`)?.scrollIntoView({ block: "start" })}
          items={solarItems} />}
        <ol className="mt-4 space-y-3">
          {board.tasks.map((x) => <TaskCard key={x.id} task={x} board={board} busy={busy} open={open?.id === x.id ? open.action : null} setOpen={(a) => { setError(null); setDone(null); setOpen(a && { id: x.id, action: a }); }} act={act(x)} />)}
        </ol>
      </>) : (
        <>
          {supervisor && solarItems.length > 0 && <SolarSystem caseId={id} lang="en" items={solarItems} />}
          {!planning && board.can_plan && <p className="mt-2 text-soft">When several departments are needed, give each one its part. The case stays one.</p>}
        </>
      )}
      {done && <p role="status" className="mt-4 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{done}</p>}
      {error && <p role="alert" className="mt-4 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
      {board.can_plan && (planning
        ? <div className="mt-4"><TaskPlanner board={board} busy={busy} onPlan={plan} onCancel={() => setPlanning(false)} /></div>
        : <button type="button" className={`btn mt-4 ${board.tasks.length ? "btn-quiet btn-sm" : "btn-primary"}`} onClick={() => { setDone(null); setError(null); setPlanning(true); }}>{board.tasks.length ? "Add a task" : "Plan the departments"}</button>)}
    </section>
  );
}
