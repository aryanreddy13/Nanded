import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, session, type ClosureResult, type GrievanceDetail, type Workload } from "../../api/client";

const ACTIVE = ["ASSIGNED", "IN_PROGRESS", "REOPENED"];

function closureMessage(r: ClosureResult): string {
  if (r.outcome === "provisionally_closed") return "Provisionally closed. The citizen can now confirm or dispute it.";
  const flags = r.red_flags.map((f) => f.replace(/_/g, " ")).join(", ");
  const seen = r.photo_check?.still_shows;
  const photo = seen ? ` The photo still looks like "${seen}" (${Math.round((r.photo_check?.confidence ?? 0) * 100)}%, recommendation).` : "";
  return `Sent to a senior officer to verify (${r.rule_id})${flags ? `: ${flags}` : ""}.${photo}`;
}

/** Work order and closure report for one case. The server checks every rule again. */
export function CaseActions({ g, onChanged }: { g: GrievanceDetail; onChanged: () => void }) {
  const me = session.get()?.officer_id;
  const active = ACTIVE.includes(g.status);
  const [staff, setStaff] = useState<Workload[]>([]);
  const [officer, setOfficer] = useState(g.officer_id ?? "");
  const [instructions, setInstructions] = useState("");
  const [action, setAction] = useState("");
  const [files, setFiles] = useState<File[]>([]);
  const [takenAt, setTakenAt] = useState("");
  const [place, setPlace] = useState<{ lat: number; lon: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (active) api.workload().then(setStaff).catch(() => setStaff([]));
  }, [active]);

  if (!active && !done) return null;

  async function run(e: FormEvent, act: () => Promise<string>, fallback: string) {
    e.preventDefault();
    setBusy(true); setDone(null); setError(null);
    try {
      setDone(await act());
      onChanged();
    } catch (err) { setError(err instanceof ApiError ? err.message : fallback); } finally { setBusy(false); }
  }

  const issue = (e: FormEvent) => run(e, async () => {
    const r = await api.workOrder({ grievance_id: g.grievance_id, officer_id: officer, instructions: instructions.trim() });
    setInstructions("");
    return `Work order ${r.work_order_id} sent to ${officer}.`;
  }, "work order failed");

  const report = (e: FormEvent) => run(e, async () => closureMessage(await api.closureReport(g.grievance_id, {
    officer_id: g.officer_id!, action_text: action.trim(), files,
    taken_at: takenAt ? new Date(takenAt).toISOString() : undefined, lat: place?.lat, lon: place?.lon,
  })), "closure report failed");

  function locate() {
    setError(null);
    if (!navigator.geolocation) { setError("This browser cannot give a location."); return; }
    navigator.geolocation.getCurrentPosition(
      (p) => setPlace({ lat: p.coords.latitude, lon: p.coords.longitude }),
      () => setError("Location not available. You can submit without it."),
    );
  }

  const field = "mt-0.5 block w-full rounded border bg-white p-2 text-xs";
  const button = "rounded-lg bg-indigo-900 px-3 py-1.5 text-xs font-semibold text-white disabled:bg-slate-300";
  return (
    <div className="mt-3 space-y-3">
      {active && (
        <form onSubmit={issue} className="space-y-2 rounded-lg border bg-stone-50 p-3 text-xs">
          <h3 className="text-sm font-semibold text-indigo-950">Work order</h3>
          <label className="block">Work order for
            <select className={field} value={officer} onChange={(e) => setOfficer(e.target.value)}>
              <option value="">Choose an officer</option>
              {g.officer_id && !staff.some((s) => s.officer_id === g.officer_id) && <option value={g.officer_id}>{g.officer_id}</option>}
              {staff.filter((s) => s.department_id === g.department_id).map((s) => (
                <option key={s.officer_id} value={s.officer_id}>{s.officer_id} · {s.name} ({s.open}/{s.max_load} open)</option>
              ))}
            </select>
          </label>
          <label className="block">Instructions
            <textarea className={field} rows={2} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
          </label>
          <button type="submit" className={button} disabled={busy || !officer || !instructions.trim()}>Issue work order</button>
        </form>
      )}
      {active && (me === g.officer_id ? (
        <form onSubmit={report} className="space-y-2 rounded-lg border bg-stone-50 p-3 text-xs">
          <h3 className="text-sm font-semibold text-indigo-950">Closure report</h3>
          <label className="block">What was done
            <textarea className={field} rows={3} maxLength={2000} value={action} onChange={(e) => setAction(e.target.value)} />
          </label>
          <label className="block">Photos
            <input className={field} type="file" multiple accept=".jpg,.jpeg,.png,.webp" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
          </label>
          <p className="text-slate-500">Up to 10 photos, 10 MB each.</p>
          <label className="block">Taken at (optional)
            <input className={field} type="datetime-local" value={takenAt} onChange={(e) => setTakenAt(e.target.value)} />
          </label>
          <div className="flex flex-wrap items-center gap-2">
            <button type="button" onClick={locate} className="rounded border bg-white px-2 py-1">Add my location</button>
            {place && <span className="text-emerald-700">Location added</span>}
          </div>
          <button type="submit" className={button} disabled={busy || action.trim().length < 5 || files.length > 10}>Submit closure report</button>
        </form>
      ) : (
        <p className="text-xs text-slate-500">{g.officer_id ? `Only ${g.officer_id}, the assigned officer, can report the closure.` : "Assign an officer before the closure can be reported."}</p>
      ))}
      {done && <p role="status" className="text-xs font-semibold text-emerald-700">{done}</p>}
      {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
    </div>
  );
}
