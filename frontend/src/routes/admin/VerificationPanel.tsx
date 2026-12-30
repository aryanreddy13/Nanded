import { useCallback, useEffect, useState } from "react";
import { ApiError, BASE, api, type VerificationAct, type VerificationCycleItem, type VerificationView } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { sentence } from "./ui";

const ACT: Record<VerificationAct, string> = {
  outcome: "Record the inspection", inspect: "Send somebody to look", approve: "Accept and close", reject: "Not fixed, reopen", more_evidence: "Ask for better evidence",
};
const ORDER: VerificationAct[] = ["outcome", "inspect", "approve", "more_evidence", "reject"];
const STAGE: Record<string, string> = { before: "Before the work", after: "After the work", inspection: "From the inspection" };
export const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

/** The buttons the server allows for one case, and the form behind each. The server checks every one again. */
export function VerificationActions({ id, can, inspectors = [], task, onDone }: {
  id: string; can: VerificationAct[]; inspectors?: VerificationView["inspectors"]; /** The inspection to answer. */ task?: string; onDone: (said: string) => void;
}) {
  const [open, setOpen] = useState<VerificationAct | null>(null);
  const [note, setNote] = useState("");
  const [officer, setOfficer] = useState("");
  const [outcome, setOutcome] = useState("RESOLVED");
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const show = (a: VerificationAct | null) => { setOpen(a); setNote(""); setFiles([]); setError(null); };

  async function send() {
    if (!open) return;
    setBusy(true); setError(null);
    const text = note.trim();
    try {
      if (open === "inspect") await api.assignFieldVerification(id, { officer_id: officer, note: text });
      else if (open === "outcome") await api.recordFieldOutcome(id, task!, { outcome, note: text, files });
      else await api.decideVerification(id, { decision: open === "more_evidence" ? "request_more_evidence" : open, note: text });
      onDone({ inspect: `${inspectors.find((o) => o.officer_id === officer)?.name ?? officer} was asked to look.`, outcome: "The inspection was saved. A supervisor decides now.", approve: "Accepted. The case is closed.", reject: "The same case is open again, with a new deadline for the rework.", more_evidence: "The department was asked for better evidence." }[open]);
      show(null);
    } catch (e) { setError(e instanceof ApiError ? sentence(e.message) : "The server could not be reached. Try again."); } finally { setBusy(false); }
  }

  const acts = ORDER.filter((a) => can.includes(a) && (a !== "outcome" || task) && (a !== "inspect" || inspectors.length > 0));
  if (!acts.length) return null;
  if (!open) return <div className="mt-3 flex flex-wrap gap-2">{acts.map((a, i) => <button key={a} type="button" className={`btn btn-sm ${i === 0 ? "btn-primary" : "btn-quiet"}`} onClick={() => show(a)}>{ACT[a]}</button>)}</div>;
  return (
    <form aria-label={ACT[open]} className="mt-3 space-y-3 rounded-xl bg-white p-4" onSubmit={(e) => { e.preventDefault(); void send(); }}>
      {open === "inspect" && (
        <label className="block font-medium">Who looks at it
          <select className="field mt-1" value={officer} onChange={(e) => setOfficer(e.target.value)}>
            <option value="">Choose somebody who did not do the repair</option>
            {inspectors.map((o) => <option key={o.officer_id} value={o.officer_id}>{o.name}</option>)}
          </select>
        </label>
      )}
      {open === "outcome" && (
        <label className="block font-medium">What you found
          <select className="field mt-1" value={outcome} onChange={(e) => setOutcome(e.target.value)}>
            <option value="RESOLVED">The problem is solved</option><option value="NOT_RESOLVED">The problem is still there</option><option value="INCONCLUSIVE">It cannot be said</option>
          </select>
        </label>
      )}
      <label className="block font-medium">{open === "inspect" ? "What to look at (optional)" : open === "outcome" ? "Describe it" : "Your reason"}
        <textarea className="field mt-1" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
      </label>
      {open === "outcome" && (
        <label className="block font-medium">Photos (up to 10)
          <input className="field mt-1" type="file" multiple accept="image/jpeg,image/png,image/webp" onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
        </label>
      )}
      {error && <p role="alert" className="font-medium text-red-600">{error}</p>}
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn btn-primary" disabled={busy || files.length > 10 || (open === "inspect" ? !officer : note.trim().length < 5)}>{ACT[open]}</button>
        <button type="button" className="btn btn-quiet" onClick={() => show(null)}>Cancel</button>
      </div>
    </form>
  );
}

function Cycle({ c, label }: { c: VerificationCycleItem; label: string }) {
  const findings = c.report_check?.findings ?? [];
  return (
    <>
      <p className="font-semibold">Repair {c.number}: {sentence(c.state)}</p>
      <p className="text-xs text-soft">{[`reported ${when(c.report?.created_at ?? c.opened_at)}`, c.report?.officer_id, c.reminders_sent > 0 && `${c.reminders_sent} reminder${c.reminders_sent > 1 ? "s" : ""} to the citizen`].filter(Boolean).join(", ")}</p>
      {c.report && <p className="mt-2 whitespace-pre-wrap">{c.report.action_text}</p>}
      {c.evidence.some((e) => e.url) && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          {c.evidence.filter((e) => e.url).map((e) => (
            <figure key={e.id}>
              <a href={BASE + e.url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-xl bg-road-tint"><img src={BASE + e.url} alt={STAGE[e.stage] ?? sentence(e.stage)} className="max-h-72 w-full object-contain" /></a>
              <figcaption className="mt-1 text-xs text-soft">{[STAGE[e.stage] ?? sentence(e.stage), e.photo_taken_at && `taken ${when(e.photo_taken_at)}`, e.photo_lat != null && "with a position", e.software && `edited with ${e.software}`].filter(Boolean).join(", ")}</figcaption>
            </figure>
          ))}
        </div>
      )}
      {c.result && (
        <div className="mt-3">
          <p className="font-medium">Evidence check: {sentence(c.result)}<RecBadge text={label} /></p>
          {findings.length > 0 && <ul className="text-soft">{findings.map((f, i) => <li key={i}>{sentence(f.code)}</li>)}</ul>}
          <p className="text-xs text-soft">A missing place or time in a photo is not a sign of cheating.</p>
        </div>
      )}
      {c.citizen_answer && <p className="mt-2 font-medium">The citizen {c.citizen_answer.answer === "ACCEPTED" ? "accepted the repair" : "said it is not fixed"}{c.citizen_answer.reason && `: ${c.citizen_answer.reason}`}</p>}
      {c.field_verifications.map((f) => (
        <p key={f.task_id} className="mt-2"><strong className="font-semibold">Inspection {f.task_id.split("-T").pop()}:</strong> {f.outcome ? sentence(f.outcome) : "under way"}{f.note && `. ${f.note}`}{f.recorded_by && <span className="text-soft"> ({f.recorded_by})</span>}</p>
      ))}
      {c.events.length > 0 && (
        <details className="mt-2">
          <summary className="cursor-pointer font-semibold">Steps ({c.events.length})</summary>
          <ol className="mt-1 space-y-1">{c.events.map((e, i) => <li key={i}><span className="text-xs text-soft">{when(e.at)}</span> {sentence(e.note)}</li>)}</ol>
        </details>
      )}
    </>
  );
}

/** Every reported repair of a case, what the evidence check found, and what this officer may do. */
export function VerificationPanel({ id, version = 0, onChanged }: { id: string; version?: number; onChanged?: () => void }) {
  const [data, setData] = useState<VerificationView | null>(null);
  const [failed, setFailed] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const load = useCallback(() => api.verification(id).then((d) => { setData(d); setFailed(false); }, () => setFailed(true)), [id]);
  useEffect(() => { void load(); }, [load, version]);

  if (failed) return <p className="border-t border-line py-5 text-soft">The verification could not be loaded.</p>;
  if (!data || data.cycles.length === 0) return null;
  const task = data.cycles[0].field_verifications.find((f) => !f.outcome)?.task_id;
  return (
    <section aria-label="Verification" className="mt-8 rounded-2xl bg-ground p-5">
      <h3 className="mb-3 text-base font-bold">Verification of the repair</h3>
      <Cycle c={data.cycles[0]} label={data.label} />
      <VerificationActions id={id} can={data.can ?? []} inspectors={data.inspectors} task={task} onDone={(said) => { setDone(said); void load(); onChanged?.(); }} />
      {done && <p role="status" className="mt-3 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{done}</p>}
      {data.cycles.length > 1 && (
        <details className="mt-4">
          <summary className="cursor-pointer font-semibold">Earlier repairs ({data.cycles.length - 1})</summary>
          {data.cycles.slice(1).map((c) => <div key={c.id} className="mt-3 border-t border-line pt-3"><Cycle c={c} label={data.label} /></div>)}
        </details>
      )}
    </section>
  );
}
