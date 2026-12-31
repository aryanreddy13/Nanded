import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, type EscalationView } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { takenOff, TRIGGERS } from "../../utils/priority";
import { Breakdown } from "./Escalations";
import { Priority, sentence } from "./ui";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
const DEADLINE = { original: "Original deadline", rework: "Rework deadline", escalation: "Deadline after escalation" } as const;

/** Who held this case, every deadline it ever had, each escalation and each change of its priority. */
export function CaseEscalation({ id, version, supervisor, closed, onChanged }: { id: string; version: number; supervisor: boolean; closed: boolean; onChanged: () => void }) {
  const [e, setE] = useState<EscalationView | null>(null);
  const [all, setAll] = useState(false);
  useEffect(() => { let on = true; api.escalation(id).then((d) => { if (on) setE(d); }).catch(() => { if (on) setE(null); }); return () => { on = false; }; }, [id, version]);
  if (!e) return null;
  const f = e.owner_figures, history = [...e.priority_history].reverse();
  return (
    <section aria-label="Priority and escalation" className="border-t border-line py-5">
      <h3 className="mb-2 text-base font-bold">Priority and escalation</h3>
      {e.human_intervention && <p className="mb-3 rounded-xl bg-red-tint p-3 font-semibold text-[#8f1c13]">Critical: human intervention required since {when(e.human_intervention.since)}. {e.authority} has been told.</p>}
      <dl className="grid grid-cols-2 gap-3">
        <div><dt className="text-xs text-soft">Held by</dt><dd className="font-semibold">{e.level_name}<span className="block font-normal text-soft">{e.officer_name ?? "Nobody yet"}</span></dd></div>
        <div><dt className="text-xs text-soft">Next deadline</dt><dd className="font-semibold">{e.due_at ? when(e.due_at) : "None"}</dd></div>
        <div><dt className="text-xs text-soft">Missed, disputed, handed up</dt><dd className="font-semibold">{e.violations}, {e.disputes}, {e.escalations}</dd></div>
        <div><dt className="text-xs text-soft">This department's cases</dt><dd className="font-semibold">{f.open_cases} open, {f.overdue_cases} overdue<span className="block font-normal text-soft">{f.average_response_hours === null ? "No first answers yet" : `Answers after ${f.average_response_hours} h on average`}</span></dd></div>
      </dl>
      {e.priority && (
        <div className="mt-4">
          <p><Priority level={e.priority.priority} score={`${e.priority.score} of 100`} /><RecBadge text={e.priority.label} /></p>
          <Breakdown components={e.priority.components} weights={e.priority.weights} />
          {takenOff(e.priority_history) && <p className="mt-1 text-xs text-soft">{takenOff(e.priority_history)}</p>}
        </div>
      )}
      {e.events.length > 0 && (
        <>
          <h4 className="mt-5 mb-2 font-semibold">What happened</h4>
          <ol className="space-y-3 border-l-2 border-line pl-4">
            {e.events.map((x, i) => (
              <li key={i}>
                <p className="font-medium">{TRIGGERS[x.trigger] ?? sentence(x.trigger)}</p>
                <p>{x.outcome === "moved" ? `${x.from_officer_id ?? "Nobody"} → ${x.to_officer_id ?? "nobody"}, level ${x.from_level} to ${x.to_level}` : x.outcome === "human_intervention" ? `No higher level. ${e.authority} was told.` : "Recorded, the level stays."}</p>
                <p className="text-xs text-soft">{when(x.at)}{x.new_due_at && `, new deadline ${when(x.new_due_at)}`}</p>
              </li>
            ))}
          </ol>
        </>
      )}
      <h4 className="mt-5 mb-2 font-semibold">Every deadline of this case</h4>
      <ul className="space-y-1.5">{e.deadlines.map((d, i) => <li key={i}><span className="font-medium">{DEADLINE[d.kind]}: {when(d.due_at)}</span><span className="block text-xs text-soft">Set {when(d.from)}. {d.reason}</span></li>)}</ul>
      <h4 className="mt-5 mb-2 font-semibold">Who held it</h4>
      <ul className="space-y-1">{e.owners.map((o, i) => <li key={i}>{o.name ?? o.officer_id ?? "Nobody"}, {o.level_name.toLowerCase()} <span className="text-xs text-soft">{o.since && `from ${when(o.since)}`}{o.until ? ` to ${when(o.until)}` : " until now"}</span></li>)}</ul>
      {history.length > 0 && (
        <>
          <h4 className="mt-5 mb-2 font-semibold">Changes of the priority</h4>
          <ol className="space-y-1.5">{(all ? history : history.slice(0, 4)).map((p, i) => <li key={i}><strong className="font-semibold">{p.previous_score === null ? p.score : `${p.previous_score} → ${p.score}`}</strong> {sentence(p.level)}<span className="block text-xs text-soft">{when(p.at)}. {p.reason}</span></li>)}</ol>
          {!all && history.length > 4 && <button type="button" className="link mt-2" onClick={() => setAll(true)}>Show {history.length - 4} more</button>}
        </>
      )}
      {supervisor && !closed && !e.human_intervention && e.priority && <Lower id={id} onChanged={onChanged} />}
    </section>
  );
}

/** The only way down for a score: a supervisor's reason with evidence, kept in the history and the ledger. */
function Lower({ id, onChanged }: { id: string; onChanged: () => void }) {
  const [b, setB] = useState({ points: "", reason: "", evidence: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const field = (k: keyof typeof b) => ({ value: b[k], onChange: (e: { target: { value: string } }) => setB({ ...b, [k]: e.target.value }) });
  async function save(ev: FormEvent) {
    ev.preventDefault(); setBusy(true); setMsg(null);
    try { const p = await api.lowerPriority(id, { points: Number(b.points), reason: b.reason.trim(), evidence: b.evidence.trim() }); setMsg(`Saved. The score is now ${p.score}.`); setB({ points: "", reason: "", evidence: "" }); onChanged(); }
    catch (e) { setMsg(e instanceof ApiError ? e.message : "This was not saved. Try again."); } finally { setBusy(false); }
  }
  return (
    <details className="mt-5">
      <summary className="cursor-pointer font-semibold">Lower the priority with evidence</summary>
      <form className="mt-3 space-y-3" onSubmit={(e) => void save(e)}>
        <label className="block font-medium">Points to take off<input className="field field-sm mt-1 w-28" type="number" min={1} max={100} required {...field("points")} /></label>
        <label className="block font-medium">Reason<textarea className="field mt-1" rows={2} minLength={10} maxLength={500} required {...field("reason")} /></label>
        <label className="block font-medium">Evidence (report, photo or task number)<input className="field mt-1" minLength={3} maxLength={200} required {...field("evidence")} /></label>
        <button type="submit" className="btn btn-quiet btn-sm" disabled={busy}>Lower the priority</button>
        {msg && <p role="status">{msg}</p>}
      </form>
    </details>
  );
}
