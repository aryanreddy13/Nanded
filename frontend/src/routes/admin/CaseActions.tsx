import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, session, type ClosureResult, type GrievanceDetail, type Workload } from "../../api/client";
import { Icon } from "../../components/Icon";
import { AssignForm } from "./AssignForm";

const ACTIVE = ["ASSIGNED", "IN_PROGRESS", "REOPENED"];
const ASSIGNABLE = [...ACTIVE, "SUBMITTED", "HUMAN_REVIEW"];

function closureMessage(r: ClosureResult): string {
  if (r.outcome === "provisionally_closed") return "Provisionally closed. The citizen can now confirm or dispute it.";
  const flags = r.red_flags.map((f) => f.replace(/_/g, " ")).join(", ");
  const seen = r.photo_check?.still_shows;
  const photo = seen ? ` The photo still looks like "${seen}" (${Math.round((r.photo_check?.confidence ?? 0) * 100)}%, recommendation).` : "";
  return `Sent to a senior officer to verify (${r.rule_id})${flags ? `: ${flags}` : ""}.${photo}`;
}

/** Assignment, work order and closure report for one case. The server checks every rule again. */
export function CaseActions({ g, onChanged }: { g: GrievanceDetail; onChanged: () => void }) {
  const me = session.get()?.officer_id;
  const active = ACTIVE.includes(g.status);
  const canAssign = (session.get()?.level ?? 0) >= 2 && ASSIGNABLE.includes(g.status);
  const [staff, setStaff] = useState<Workload[]>([]);
  const [officer, setOfficer] = useState(g.officer_id ?? "");
  const [instructions, setInstructions] = useState("");
  const [action, setAction] = useState("");
  const [files, setFiles] = useState<{ file: File; stage: "before" | "after" }[]>([]);
  const [takenAt, setTakenAt] = useState("");
  const [place, setPlace] = useState<{ lat: number; lon: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (active) api.workload().then(setStaff).catch(() => setStaff([]));
  }, [active, g.officer_id]);

  const [waiting, setWaiting] = useState(false);
  useEffect(() => {
    let live = true;
    if (active && me === g.officer_id) api.closureReports(g.grievance_id).then((r) => { if (live) setWaiting(r.waiting); }, () => {});
    return () => { live = false; };
  }, [active, me, g.grievance_id, g.officer_id, done]);

  if (!active && !done && !canAssign) return null;

  async function run(e: FormEvent | null, act: () => Promise<string>, fallback: string) {
    e?.preventDefault();
    setBusy(true); setDone(null); setError(null);
    try {
      setDone(await act());
      onChanged();
    } catch (err) { setError(err instanceof ApiError ? err.message : fallback); } finally { setBusy(false); }
  }

  const assign = (to: string, category?: string) => run(null, async () => {
    await api.assign(g.grievance_id, { officer_id: to, category_id: category });
    setOfficer(to);
    return `Assigned to ${to}.`;
  }, "The case was not assigned. Try again.");

  const issue = (e: FormEvent) => run(e, async () => {
    const r = await api.workOrder({ grievance_id: g.grievance_id, officer_id: officer, instructions: instructions.trim() });
    setInstructions("");
    return `Work order ${r.work_order_id} sent to ${officer}.`;
  }, "The work order was not sent. Try again.");

  const report = (e: FormEvent) => run(e, async () => closureMessage(await api.closureReport(g.grievance_id, {
    officer_id: g.officer_id!, action_text: action.trim(), files: files.map((f) => f.file), stages: files.map((f) => f.stage),
    taken_at: takenAt ? new Date(takenAt).toISOString() : undefined, lat: place?.lat, lon: place?.lon,
  })), "The closure report was not sent. Try again.");

  function locate() {
    setError(null);
    if (!navigator.geolocation) { setError("This browser cannot give a location."); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => setPlace({ lat: p.coords.latitude, lon: p.coords.longitude }),
      () => setError("Location not available. You can submit without it."),
    );
  }

  return (
    <div className="mt-8 space-y-4">
      {canAssign && (
        <section className="rounded-2xl bg-ground p-5">
          <h3 className="mb-3 text-base font-bold">{g.officer_id ? "Give it to another officer" : "Assign an officer"}</h3>
          <AssignForm id={g.grievance_id} category={g.category_id} current={g.officer_id} disabled={busy} action={g.officer_id ? "Reassign" : "Assign"} onAssign={(o, c) => void assign(o, c)} />
        </section>
      )}
      {active && (
        <form onSubmit={issue} className="space-y-4 rounded-2xl bg-ground p-5">
          <h3 className="text-base font-bold">Work order</h3>
          <label className="block font-medium">Work order for
            <select className="field mt-1" value={officer} onChange={(e) => setOfficer(e.target.value)}>
              <option value="">Choose an officer</option>
              {g.officer_id && !staff.some((s) => s.officer_id === g.officer_id) && <option value={g.officer_id}>{g.officer_id}</option>}
              {staff.filter((s) => s.department_id === g.department_id).map((s) => (
                <option key={s.officer_id} value={s.officer_id}>{s.name}, {s.officer_id} ({s.open} of {s.max_load} open)</option>
              ))}
            </select>
          </label>
          <label className="block font-medium">Instructions
            <textarea className="field mt-1" rows={2} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy || !officer || !instructions.trim()}>Issue work order</button>
        </form>
      )}
      {active && (me === g.officer_id && waiting ? (
        <p className="rounded-2xl bg-ground p-5 font-medium">Your closure report is waiting for a senior officer. You can send another only after they decide.</p>
      ) : me === g.officer_id ? (
        <form onSubmit={report} className="space-y-4 rounded-2xl bg-ground p-5">
          <h3 className="text-base font-bold">Closure report</h3>
          <label className="block font-medium">What was done
            <textarea className="field mt-1" rows={3} maxLength={2000} value={action} onChange={(e) => setAction(e.target.value)} />
          </label>
          {g.evidence_mode === "before_after" && <p className="font-medium">This category needs a photo from before the work and one from after. The citizen's photo counts as the one from before.</p>}
          {g.evidence_mode === "officer_note" && <p className="font-medium">This category needs a clear work note. Photos are optional.</p>}
          <div>
            <label className="block font-medium">Photos
              <input className="field mt-1" type="file" multiple accept=".jpg,.jpeg,.png,.webp" onChange={(e) => setFiles(Array.from(e.target.files ?? [], (file) => ({ file, stage: "after" as const })))} />
            </label>
            <p className="mt-1 text-xs text-soft">Up to 10 photos, 10 MB each.</p>
            {files.length > 0 && (
              <ul className="mt-2 space-y-2">
                {files.map((f, i) => (
                  <li key={i}><label className="flex flex-wrap items-center justify-between gap-3"><span className="min-w-0 break-all">{f.file.name}</span>
                    <select aria-label={f.file.name} className="field field-sm w-auto" value={f.stage} onChange={(e) => setFiles(files.map((x, j) => (j === i ? { ...x, stage: e.target.value as "before" | "after" } : x)))}>
                      <option value="before">Before the work</option><option value="after">After the work</option>
                    </select></label></li>
                ))}
              </ul>
            )}
          </div>
          <label className="block font-medium">Taken at (optional)
            <input className="field mt-1" type="datetime-local" value={takenAt} onChange={(e) => setTakenAt(e.target.value)} />
          </label>
          <div className="flex flex-wrap items-center gap-3">
            <button type="submit" className="btn btn-primary" disabled={busy || action.trim().length < 5 || files.length > 10}>Submit closure report</button>
            <button type="button" onClick={locate} className="btn btn-quiet"><Icon name="pin" />Add my location</button>
            {place && <span className="font-medium text-road">Location added</span>}
          </div>
        </form>
      ) : (
        <p className="text-soft">{g.officer_id ? `Only ${g.officer_id}, the assigned officer, can report the closure.` : "Assign an officer before the closure can be reported."}</p>
      ))}
      {done && <p role="status" className="rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{done}</p>}
      {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
    </div>
  );
}
