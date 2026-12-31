import { useState } from "react";
import { ApiError, api, type GrievanceDetail, type Guess, type PlaceChoice } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { PlaceForm } from "./PlaceForm";
import { sentence } from "./ui";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

/** The departments the AI thought of, best first, each with its reasons. */
export function Guesses({ items }: { items: Guess[] }) {
  if (!items.length) return null;
  return (
    <div>
      <p className="font-semibold">Departments the AI thinks of<RecBadge text="recommendation" /></p>
      <ol className="mt-2 space-y-2">
        {items.map((x) => (
          <li key={x.department_id} className="grid grid-cols-[3.25rem_1fr] gap-3">
            <strong className="text-[1.125rem] leading-snug">{Math.round(x.score)}<span className="sr-only"> of 100 points</span></strong>
            <span><span className="font-medium">{x.department_name}</span>{x.work && <span className="text-soft">, {x.work}</span>}
              <span className="block text-xs text-soft">{x.reasons.map(sentence).join(". ")}</span></span>
          </li>
        ))}
      </ol>
      <p className="mt-2 text-xs text-soft">Points out of 100{items[0].profile && `, weights “${items[0].profile}” version ${items[0].weights_version ?? 1}`}.</p>
    </div>
  );
}

/** Accept or Transfer for the department, the choice of a department for the supervisor, and how the case has moved. */
export function CaseHandover({ g, onChanged }: { g: GrievanceDetail; onChanged: () => void }) {
  const h = g.handover;
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!h) return null;
  const can = h.can ?? [], moves = h.moves ?? [], asked = moves.find((m) => m.state === "asked");
  if (!can.length && !moves.length && !h.waiting && !done) return null;

  async function run(act: () => Promise<string>) {
    setBusy(true); setDone(null); setError(null);
    try { setDone(await act()); setOpen(false); onChanged(); }
    catch (e) { setError(e instanceof ApiError ? sentence(e.message) : "The server could not be reached. Try again."); }
    finally { setBusy(false); }
  }
  const accept = () => run(async () => { await api.accept(g.grievance_id); return "Accepted. The citizen was told, and the work can begin."; });
  const transfer = (c: PlaceChoice) => run(async () => {
    const r = await api.transfer(g.grievance_id, { department_id: c.department_id, category_id: c.category_id, reason: c.note ?? "" });
    return r.state === "done" ? "Transferred. The other department and the citizen were told." : `The supervisor decides now: ${r.why ?? "your request was sent"}.`;
  });
  const place = (c: PlaceChoice) => run(async () => { await api.assign(g.grievance_id, c); return "Sent. The department and the citizen were told."; });

  return (
    <section aria-label="Department" className="mt-8 space-y-4 rounded-2xl bg-ground p-5">
      {asked && (
        <p className="rounded-xl bg-marigold-tint p-4 font-medium">{asked.from_name ?? "The department"} wants to transfer this case to {asked.to_name}: {asked.reason}{" "}
          <span className="block font-normal text-soft">The supervisor decides{asked.why && `, because ${asked.why === "confidential" ? "the case is confidential" : asked.why === "returned" ? "that department had it before" : "it was transferred too often"}`}.</span></p>
      )}
      {h.waiting && !asked && (
        <div>
          <h3 className="text-base font-bold">{can.includes("accept") ? "Is this case yours?" : "Waiting for the department to accept"}</h3>
          {h.accept_by && <p className="mt-1 text-soft">Please answer by {when(h.accept_by)}. After that the supervisor is told.</p>}
          {h.ai_unsure && <p className="mt-2 font-medium">The AI was not sure about this department. Please check it.</p>}
          {h.final && <p className="mt-2">The supervisor chose this department for good, so it cannot be transferred.</p>}
        </div>
      )}
      {(h.waiting || can.includes("place")) && <Guesses items={h.ranking ?? []} />}
      {!open && can.length > 0 && (
        <div className="flex flex-wrap gap-3">
          {can.includes("accept") && <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void accept()}>Accept</button>}
          {can.includes("transfer") && <button type="button" className="btn btn-quiet" disabled={busy} onClick={() => { setDone(null); setOpen(true); }}>Transfer to another department</button>}
          {can.includes("place") && <button type="button" className={`btn ${g.officer_id ? "btn-quiet" : "btn-primary"}`} disabled={busy} onClick={() => { setDone(null); setOpen(true); }}>{asked ? "Decide" : g.officer_id ? "Send to another department" : "Choose the department"}</button>}
        </div>
      )}
      {open && (can.includes("transfer")
        ? <PlaceForm id={g.grievance_id} mode="transfer" category={g.category_id} action="Transfer" busy={busy} onSend={(c) => void transfer(c)} onCancel={() => setOpen(false)} />
        : <PlaceForm id={g.grievance_id} mode="place" category={g.category_id} suggested={asked ? { department_id: asked.to, category_id: asked.to_category_id } : h.ranking?.[0]} action="Send" busy={busy} onSend={(c) => void place(c)} onCancel={() => setOpen(false)} />)}
      {done && <p role="status" className="rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{done}</p>}
      {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
      {moves.length > 0 && (
        <details>
          <summary className="cursor-pointer font-semibold">Moved between departments ({moves.length})</summary>
          <ol className="mt-2 space-y-2">
            {moves.map((m) => (
              <li key={m.id} className="border-l-4 border-line pl-3">
                <strong className="font-semibold">{m.from_name ?? "New"} to {m.to_name}</strong>
                <span className="text-soft">{{ asked: ", asked for", refused: ", not agreed", decided: ", decided by the supervisor" }[m.state] ?? ""}</span>
                <span className="block break-words">{m.reason}</span>
                {m.note && <span className="block break-words">Supervisor: {m.note}</span>}
                <span className="block text-xs text-soft">{when(m.at)}</span>
              </li>
            ))}
          </ol>
          <p className="mt-2 text-xs text-soft">Moving a case never changes its deadline.</p>
        </details>
      )}
    </section>
  );
}
