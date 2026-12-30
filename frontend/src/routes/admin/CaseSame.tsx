import { useState } from "react";
import { ApiError, api, type CitizenUpdate, type GrievanceDetail, type UrgentReason } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { AreaForm } from "./AreaIncidents";
import { statusName } from "./ui";

const WHY: Record<UrgentReason, string> = { danger: "someone is hurt or in danger", worse: "it got worse", near_site: "near a school or hospital", other: "another reason" };
const KIND = { same: "Same problem, linked by the supervisor", help: "Needs help personally", still: "Still a problem at this citizen's place" };
const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

function Update({ u, id, onDone }: { u: CitizenUpdate; id: string; onDone: () => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const waits = u.urgent && !u.answered_at;
  async function send() {
    setBusy(true); setError(null);
    try { await api.answerUpdate(id, u.id, text.trim()); onDone(); } catch (e) { setError(e instanceof ApiError ? e.message : "The server could not be reached. Try again."); } finally { setBusy(false); }
  }
  return (
    <li className={`rounded-2xl p-5 ${waits ? "bg-marigold-tint" : "bg-ground"}`}>
      <p className="font-semibold">
        {u.emergency ? "Emergency words from the citizen" : u.urgent ? `Citizen says urgent${u.reason ? `: ${WHY[u.reason]}` : ""}` : "Citizen update"}
        <span className="font-normal text-soft"> {when(u.at)}{u.from_follower && ", from somebody who follows the case"}</span>
      </p>
      {u.text && <p className="mt-1 whitespace-pre-wrap">{u.text}</p>}
      {u.photos.length > 0 && <p className="mt-1 text-xs text-soft">{u.photos.length === 1 ? "1 photo" : `${u.photos.length} photos`} added, shown with the photos of the case</p>}
      {waits && u.reply_by && <p className={`mt-1 text-xs font-semibold ${u.late ? "text-red-600" : "text-road-deep"}`}>{u.late ? "Answer is late, the supervisor is told. It was due " : "Answer by "}{when(u.reply_by)}</p>}
      {u.answered_at ? <p className="mt-2"><span className="text-soft">Answered {when(u.answered_at)}:</span> {u.answer}</p> : (
        <form className="mt-3 flex flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); void send(); }}>
          <label className="min-w-60 flex-1 text-xs font-medium">Answer to the citizen
            <input className="field field-sm mt-1" minLength={5} maxLength={1000} value={text} onChange={(e) => setText(e.target.value)} />
          </label>
          <button type="submit" disabled={busy || text.trim().length < 5} className="btn btn-primary btn-sm">Send answer</button>
        </form>
      )}
      {error && <p role="alert" className="mt-2 font-medium text-red-600">{error}</p>}
    </li>
  );
}

/** What citizens added, who else is affected, and the cases beside this one. Nobody is named. */
export function CaseSame({ g, supervisor, onChanged }: { g: GrievanceDetail; supervisor: boolean; onChanged: () => void }) {
  const [area, setArea] = useState(false);
  const ups = [...(g.citizen_updates ?? [])].sort((a, b) => Number(b.urgent && !b.answered_at) - Number(a.urgent && !a.answered_at));
  const said = (g.followers ?? []).filter((f) => f.words || f.own_case_id), linked = g.linked_cases ?? [];
  return (
    <>
      {g.area_incident && <p className="mt-3 w-fit rounded-lg bg-marigold-tint px-3 py-1.5 font-semibold">Area incident: {g.area_incident.title}</p>}
      {g.main_case && <p className="mt-3 font-medium">{g.link_kind ? KIND[g.link_kind] : "Belongs to"}. Main case {g.main_case.grievance_id}: {statusName(g.main_case.status)}{g.main_case.closed_with && ", this case was closed with it"}</p>}
      {ups.length > 0 && <ul className="mt-5 space-y-3" aria-label="Citizen updates">{ups.map((u) => <Update key={u.id} u={u} id={g.grievance_id} onDone={onChanged} />)}</ul>}
      {linked.length > 0 && (
        <section className="mt-5">
          <h3 className="text-base font-bold">Linked cases</h3>
          <ul className="mt-2 space-y-1">{linked.map((x) => <li key={x.grievance_id}><strong className="font-semibold">{x.grievance_id}</strong> <span className={x.kind === "help" ? "font-semibold text-red-600" : "text-soft"}>{KIND[x.kind]}</span> <span className="text-soft">{[x.locality, statusName(x.status)].filter(Boolean).join(", ")}</span></li>)}</ul>
        </section>
      )}
      {said.length > 0 && (
        <details className="mt-5">
          <summary className="cursor-pointer font-semibold">What the people who joined wrote ({said.length})</summary>
          <ul className="mt-2 space-y-2">{said.map((f, i) => <li key={i} className="rounded-xl bg-ground p-4"><span className="text-xs text-soft">{when(f.joined_at)}{f.own_case_id && `, has a case of their own: ${f.own_case_id}`}</span>{f.words && <p>{f.words}</p>}</li>)}</ul>
        </details>
      )}
      {supervisor && !!g.people && !g.main_case && !g.area_incident && g.status !== "CLOSED" && (
        <div className="mt-5">
          <button type="button" className="link" aria-expanded={area} onClick={() => setArea(!area)}>Mark as an area incident</button>
          {area && <AreaForm id={g.grievance_id} onDone={() => { setArea(false); onChanged(); }} />}
        </div>
      )}
      {ups.some((u) => u.urgent) && <p className="mt-3 text-xs text-soft">The priority follows new facts, not the number of messages. <RecBadge text="recommendation" /></p>}
    </>
  );
}
