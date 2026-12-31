import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, session, type ClosureResult, type GrievanceDetail } from "../../api/client";
import { Icon } from "../../components/Icon";

const ACTIVE = ["ASSIGNED", "IN_PROGRESS", "REOPENED"];

function closureMessage(r: ClosureResult): string {
  const noted = r.red_flags.length ? ` The checks noted: ${r.red_flags.map((f) => f.replace(/_/g, " ")).join(", ")} (recommendation).` : "";
  if (r.outcome === "provisionally_closed") return `Sent to the citizen for approval. When they approve, the case closes and the supervisor gets the final report by email.${noted}`;
  const flags = r.red_flags.map((f) => f.replace(/_/g, " ")).join(", ");
  const seen = r.photo_check?.still_shows;
  const photo = seen ? ` The photo still looks like "${seen}" (${Math.round((r.photo_check?.confidence ?? 0) * 100)}%, recommendation).` : "";
  return `Sent to the supervisor to verify (${r.rule_id})${flags ? `: ${flags}` : ""}.${photo}`;
}

/** The supervisor's instruction to the department, and the department's final report. The server checks every rule again. */
export function CaseActions({ g, onChanged }: { g: GrievanceDetail; onChanged: () => void }) {
  const me = session.get()?.officer_id, sup = (session.get()?.level ?? 0) >= 2;
  const active = ACTIVE.includes(g.status);
  const [instructions, setInstructions] = useState("");
  const [action, setAction] = useState("");
  const [files, setFiles] = useState<{ file: File; stage: "before" | "after" }[]>([]);
  const [takenAt, setTakenAt] = useState("");
  const [place, setPlace] = useState<{ lat: number; lon: number } | null>(null);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const mine = active && me === g.officer_id, waits = !!g.handover?.waiting;
  const [waiting, setWaiting] = useState(false);
  useEffect(() => {
    let live = true;
    if (mine) api.closureReports(g.grievance_id).then((r) => { if (live) setWaiting(r.waiting); }, () => {});
    return () => { live = false; };
  }, [mine, g.grievance_id, done]);

  if (!done && (!active || !g.officer_id || (waits && !sup))) return null;

  async function run(e: FormEvent | null, act: () => Promise<string>, fallback: string) {
    e?.preventDefault();
    setBusy(true); setDone(null); setError(null);
    try {
      setDone(await act());
      onChanged();
    } catch (err) { setError(err instanceof ApiError ? err.message : fallback); } finally { setBusy(false); }
  }

  const issue = (e: FormEvent) => run(e, async () => {
    await api.workOrder({ grievance_id: g.grievance_id, instructions: instructions.trim() });
    setInstructions("");
    return "The instruction was sent to the department.";
  }, "The instruction was not sent. Try again.");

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
      {sup && active && g.officer_id && (
        <form onSubmit={issue} className="space-y-4 rounded-2xl bg-ground p-5">
          <h3 className="text-base font-bold">Instruction to the department</h3>
          <label className="block font-medium">What it should do
            <textarea className="field mt-1" rows={2} maxLength={2000} value={instructions} onChange={(e) => setInstructions(e.target.value)} />
          </label>
          <button type="submit" className="btn btn-primary" disabled={busy || !instructions.trim()}>Send the instruction</button>
        </form>
      )}
      {mine && !waits && (waiting ? (
        <p className="rounded-2xl bg-ground p-5 font-medium">Your report is waiting for the supervisor, because the citizen cannot be asked. You can send another after the decision.</p>
      ) : (
        <form onSubmit={report} className="space-y-4 rounded-2xl bg-ground p-5">
          <h3 className="text-base font-bold">Final report</h3>
          <label className="block font-medium">What was done
            <textarea className="field mt-1" rows={3} maxLength={2000} value={action} onChange={(e) => setAction(e.target.value)} />
          </label>
          {action.trim().length < 5 && <p className="text-soft">Write at least 5 characters about the work. Then you can submit the report.</p>}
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
            <button type="submit" className="btn btn-primary" disabled={busy || action.trim().length < 5 || files.length > 10}>Submit the final report</button>
            <button type="button" onClick={locate} className="btn btn-quiet"><Icon name="pin" />Add my location</button>
            {place && <span className="font-medium text-road">Location added</span>}
          </div>
        </form>
      ))}
      {done && <p role="status" className="rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{done}</p>}
      {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
    </div>
  );
}
