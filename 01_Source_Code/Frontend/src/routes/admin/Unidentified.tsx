import { useEffect, useState } from "react";
import { ApiError, api, type Assessment, type PlaceChoice, type Proposal, type Unidentified as Row } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { Icon } from "../../components/Icon";
import { timeLeft } from "../../utils/countdown";
import { useLoad } from "../../utils/useLoad";
import { Guesses } from "./CaseHandover";
import { PlaceForm } from "./PlaceForm";
import { CaseLink, ListState, PageHead, Priority, sentence } from "./ui";

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
const CAUSE: Record<string, string> = {
  no_category: "It fits no type of problem we know", low_confidence: "The AI is not sure enough", conflict: "The AI's readings contradict each other",
  ai_unavailable: "The AI was not available, and the words point to no department", outside: "The place is outside this area", policy: "The policy in force asks for a person here",
};
const STEP: Record<string, string> = {
  emergency: "This may be an emergency: check first that help is on its way", check_place: "Check where the problem is", ask_citizen: "Ask the citizen for what is missing",
  confirm_recommended: "Confirm the owner the departments named", ask_departments: "Ask the possible departments", confirm_guess: "Check the AI's guess and send it", decide: "Choose the department", decide_transfer: "Agree by sending it to that department, or choose where it stays",
};
const VERDICT: Record<string, string> = { owner: "Says it is theirs", part: "Can do a part", not_ours: "Says it is not theirs" };
type Action = "place" | "departments" | "citizen";

export function TimeLeft({ due, done }: { due: string; done?: boolean }) {
  const [, tick] = useState(0);
  useEffect(() => { const t = setInterval(() => tick((n) => n + 1), 30_000); return () => clearInterval(t); }, []);
  if (done) return <span className="font-medium text-road">Answered</span>;
  const { text, late } = timeLeft(due);
  return <span className={late ? "font-semibold text-red-600" : "font-semibold"}>{text}</span>;
}

/** What each department said, side by side; nobody's answer replaces another's. */
function Answers({ row }: { row: Row }) {
  const { asked, recommended: rec } = row.assessments;
  if (!asked.length) return null;
  const name = (id: string) => asked.find((a) => a.department_id === id)?.name ?? id;
  return (
    <div>
      <h4 className="font-semibold">What the departments say</h4>
      <ul className="mt-2 grid gap-3 md:grid-cols-2">
        {asked.map((a: Assessment) => (
          <li key={a.department_id} className="rounded-xl bg-ground p-4">
            <p className="font-semibold">{a.name}</p>
            {a.verdict ? (<>
              <p className={a.verdict === "not_ours" ? "text-soft" : "font-medium text-road-deep"}>{VERDICT[a.verdict]}</p>
              <p className="mt-1 break-words">{a.finding}</p>
              {a.evidence && <p className="mt-1 break-words"><span className="text-soft">Evidence: </span>{a.evidence}</p>}
              {a.action && <p className="mt-1 break-words"><span className="text-soft">Would do: </span>{a.action}</p>}
              {a.after.length > 0 && <p className="mt-1 text-soft">After {a.after.map(name).join(" and ")}</p>}
            </>) : <p className="text-soft">No answer yet, <TimeLeft due={a.due_at} /></p>}
          </li>
        ))}
      </ul>
      {rec && (
        <p className={`mt-3 rounded-xl p-4 ${rec.disagreement ? "bg-red-tint" : "bg-road-tint"}`}>
          <strong className="font-semibold">{rec.primary ? `Owner: ${name(rec.primary)}` : "No owner yet"}</strong><RecBadge text={rec.label} />
          <span className="block">{sentence(rec.reason)}.{rec.secondary.length > 0 && ` Helps: ${rec.secondary.map(name).join(", ")}.`}</span>
          {rec.disagreement && <span className="block font-medium">The departments do not agree. You decide who owns it.</span>}
        </p>
      )}
    </div>
  );
}

function Ask({ row, busy, onSend, onCancel }: { row: Row; busy: boolean; onSend: (ids: string[], question: string) => void; onCancel: () => void }) {
  const [all, setAll] = useState<{ department_id: string; name: string }[]>(row.guesses.map((g) => ({ department_id: g.department_id, name: g.department_name })));
  const [ids, setIds] = useState<string[]>(row.guesses.map((g) => g.department_id));
  const [question, setQuestion] = useState("Is this your work? What would you do, and who else is needed?");
  useEffect(() => { let live = true; api.places(row.grievance_id).then((p) => { if (live) setAll(p); }, () => {}); return () => { live = false; }; }, [row.grievance_id]);
  const asked = row.assessments.asked.map((a) => a.department_id), open = all.filter((d) => !asked.includes(d.department_id)), chosen = ids.filter((d) => !asked.includes(d));
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSend(chosen, question.trim()); }}>
      <fieldset><legend className="font-medium">Departments to ask at the same time</legend>
        <div className="mt-1 grid gap-x-6 sm:grid-cols-2">
          {open.map((d) => (
            <label key={d.department_id} className="flex items-start gap-2 py-1.5"><input type="checkbox" className="mt-1 size-4 shrink-0" checked={ids.includes(d.department_id)}
              onChange={(e) => setIds(e.target.checked ? [...ids, d.department_id] : ids.filter((x) => x !== d.department_id))} />{d.name}</label>
          ))}
        </div>
      </fieldset>
      <label className="block font-medium">Question<textarea className="field mt-1" rows={2} maxLength={500} value={question} onChange={(e) => setQuestion(e.target.value)} /></label>
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn btn-primary" disabled={busy || !chosen.length || chosen.length > 8 || question.trim().length < 5}>Ask {chosen.length || ""} department{chosen.length === 1 ? "" : "s"}</button>
        <button type="button" className="btn btn-quiet" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function AskCitizen({ busy, onSend, onCancel }: { busy: boolean; onSend: (question: string) => void; onCancel: () => void }) {
  const [question, setQuestion] = useState("");
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); onSend(question.trim()); }}>
      <label className="block font-medium">Question to the citizen<textarea className="field mt-1" rows={2} maxLength={500} value={question} onChange={(e) => setQuestion(e.target.value)} /></label>
      <p className="text-soft">Everybody with the complaint number can read the question on the tracking page, so do not write private details. The answer is only for you and the department.</p>
      <div className="flex flex-wrap gap-3">
        <button type="submit" className="btn btn-primary" disabled={busy || question.trim().length < 5}>Ask the citizen</button>
        <button type="button" className="btn btn-quiet" onClick={onCancel}>Cancel</button>
      </div>
    </form>
  );
}

function Card({ row, onOpen, onDone }: { row: Row; onOpen: (id: string) => void; onDone: (message: string) => void }) {
  const [open, setOpen] = useState<Action | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const rec = row.assessments.recommended, id = row.grievance_id;

  async function run(act: () => Promise<unknown>, said: string) {
    setBusy(true); setError(null);
    try { await act(); setOpen(null); onDone(said); }
    catch (e) { setError(e instanceof ApiError ? sentence(e.message) : "The server could not be reached. Try again."); }
    finally { setBusy(false); }
  }
  const running = row.processing.filter((c) => c.state === "queued" || c.state === "running").length, broken = row.processing.filter((c) => c.state === "failed").length;
  const suggested = row.asked ?? (rec?.primary ? { department_id: rec.primary, secondary: rec.secondary } : row.guesses[0]);
  return (
    <li className="sheet space-y-4 p-5 md:p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <span><CaseLink id={id} people={row.people} onOpen={onOpen} /> <span className="text-soft">{[row.locality, row.taluka].filter(Boolean).join(", ") || "No place given"}</span></span>
        <Priority level={row.priority} />
      </div>
      {row.emergency && <p className="flex w-fit gap-2 rounded-lg bg-red-600 px-3 py-2 font-semibold text-white"><Icon name="alert" size={20} />Safety risk: the citizen was shown 108/112</p>}
      <div>
        <p className="max-w-[75ch] text-[1.125rem] leading-snug break-words whitespace-pre-wrap">{row.text}</p>
        {row.english && row.english !== row.text && <p className="mt-1 max-w-[75ch] text-soft">In English: {row.english}</p>}
      </div>
      <p className="font-medium">{row.asked ? `${row.department_name ?? "The department"} wants to transfer it: ${row.asked.reason}. You decide, because ${row.asked.why}.` : CAUSE[row.cause ?? ""] ?? sentence(row.reason)}</p>
      <dl className="grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
        {([
          ["Submitted", when(row.submitted_at)],
          ["Answer due (24 h)", row.first_response ? <TimeLeft key="t" due={row.first_response.due_at} done={!!row.first_response.responded_at} /> : "Not set"],
          ["AI reading", <span key="c">{row.category_name ?? "No type"}, {Math.round(row.confidence * 100)}% sure<RecBadge text="recommendation" /></span>],
          ["Automatic checks", broken ? `${broken} failed` : running ? `${running} still running` : "Finished"],
        ] as const).map(([k, v]) => <div key={k}><dt className="text-xs text-soft">{k}</dt><dd className="font-medium">{v}</dd></div>)}
      </dl>
      <Guesses items={row.guesses} />
      <Answers row={row} />
      {row.asked_citizen.length > 0 && (
        <div><h4 className="font-semibold">Asked the citizen</h4>
          <ul className="mt-1 space-y-2">{row.asked_citizen.map((q) => <li key={q.id}>{q.question}<span className={`block ${q.answered ? "font-medium" : "text-soft"}`}>{q.answered ? q.answer : "No answer yet"}</span></li>)}</ul></div>
      )}
      {row.next_steps.length > 0 && !open && <p><span className="font-semibold">What usually helps: </span>{row.next_steps.map((s) => STEP[s] ?? sentence(s)).join(". ")}.</p>}
      {!open ? (
        <div className="flex flex-wrap gap-3">
          <button type="button" className="btn btn-primary" onClick={() => setOpen("place")}>Choose the department</button>
          {!row.asked && <button type="button" className="btn btn-quiet" onClick={() => setOpen("departments")}>Ask departments</button>}
          <button type="button" className="btn btn-quiet" onClick={() => setOpen("citizen")}>Ask the citizen</button>
        </div>
      ) : (
        <div className="rounded-xl bg-ground p-4">
          {open === "place" && <PlaceForm id={id} mode="place" category={row.category_id} suggested={suggested} action="Send" busy={busy} onSend={(c: PlaceChoice) => void run(() => api.assign(id, c), `${id} was sent. The department and the citizen were told.`)} onCancel={() => setOpen(null)} />}
          {open === "departments" && <Ask row={row} busy={busy} onSend={(ids, q) => void run(() => api.askDepartments(id, { department_ids: ids, question: q }), `${id}: the departments were asked.`)} onCancel={() => setOpen(null)} />}
          {open === "citizen" && <AskCitizen busy={busy} onSend={(q) => void run(() => api.askCitizen(id, q), `${id}: the citizen was asked.`)} onCancel={() => setOpen(null)} />}
        </div>
      )}
      {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
    </li>
  );
}

/** Corrections that repeat. Reading them changes nothing: a new type or rule comes with a policy update. */
function Proposals({ version }: { version: number }) {
  const { data } = useLoad<Proposal[]>(() => api.proposals(), version);
  if (!data?.length) return null;
  return (
    <section className="mt-12">
      <h3 className="text-[1.25rem] font-bold">What your decisions suggest<RecBadge text="recommendation" /></h3>
      <p className="mt-1 max-w-[70ch] text-soft">The same correction was made several times. Nothing changes by itself: an administrator can take it up in the next policy update.</p>
      <ul className="sheet mt-4 px-5">{data.map((p) => <li key={p.text} className="border-b border-line py-3 last:border-0">{p.text}<span className="block text-xs text-soft">{p.cases.join(", ")}</span></li>)}</ul>
    </section>
  );
}

/** Complaints that no department clearly owns, and transfers the supervisor has to decide. */
export function Unidentified({ onOpen, version = 0, onChanged }: { onOpen: (id: string) => void; version?: number; onChanged: () => void }) {
  const { data, failed, reload } = useLoad<Row[]>(() => api.unidentified(), version);
  const [msg, setMsg] = useState<string | null>(null);
  return (
    <section>
      <PageHead title="Uncategorised Complaints – Supervisor Review" note="No department clearly owns these, so you choose one. The citizen gets an answer from a person within 24 hours of submitting." />
      {msg && <p role="status" className="mb-4 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{msg}</p>}
      <ListState data={data} failed={failed} reload={() => void reload()} empty="Every complaint has its department.">
        <ul className="space-y-4">{(data ?? []).map((r) => <Card key={r.grievance_id} row={r} onOpen={onOpen} onDone={(m) => { setMsg(m); void reload(); onChanged(); }} />)}</ul>
      </ListState>
      <Proposals version={version} />
    </section>
  );
}
