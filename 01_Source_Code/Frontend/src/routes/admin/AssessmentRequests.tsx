import { useEffect, useState } from "react";
import { ApiError, api, type Account, type AssessmentRequest, type Verdict } from "../../api/client";
import { useLoad } from "../../utils/useLoad";
import { TimeLeft } from "./Unidentified";
import { ListState, PageHead, sentence } from "./ui";

const VERDICTS: [Verdict, string][] = [["owner", "Yes, this is our work"], ["part", "We can do a part of it"], ["not_ours", "No, this is not our work"]];

function Request({ r, me, departments, onDone }: { r: AssessmentRequest; me: string; departments: Account[]; onDone: () => void }) {
  const [verdict, setVerdict] = useState<Verdict | null>(null);
  const [finding, setFinding] = useState("");
  const [evidence, setEvidence] = useState("");
  const [action, setAction] = useState("");
  const [after, setAfter] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function send() {
    setBusy(true); setError(null);
    try { await api.assess(r.grievance_id, { verdict: verdict!, finding: finding.trim(), evidence: evidence.trim(), action: verdict === "not_ours" ? "" : action.trim(), after: after && verdict !== "not_ours" ? [after] : [] }); onDone(); }
    catch (e) { setError(e instanceof ApiError ? sentence(e.message) : "The server could not be reached. Try again."); }
    finally { setBusy(false); }
  }
  return (
    <li className="sheet p-5 md:p-6">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1">
        <strong className="font-semibold">{r.grievance_id}</strong>
        {r.answered_at ? <span className="font-medium text-road">Answered, the supervisor decides</span> : <TimeLeft due={r.due_at} />}
      </div>
      {r.emergency && <p className="mt-2 w-fit rounded-lg bg-red-600 px-3 py-1.5 font-semibold text-white">Safety risk</p>}
      <p className="mt-2 max-w-[75ch] text-[1.125rem] leading-snug break-words">{r.text}</p>
      {r.english && r.english !== r.text && <p className="mt-1 text-soft">In English: {r.english}</p>}
      <p className="mt-1 text-soft">{[r.locality, r.taluka].filter(Boolean).join(", ")}</p>
      <p className="mt-3 font-medium">The supervisor asks: {r.question}</p>
      {r.verdict ? <p className="mt-3 rounded-xl bg-ground p-4"><strong className="font-semibold">Your answer: {VERDICTS.find(([v]) => v === r.verdict)?.[1]}</strong><span className="block break-words">{r.finding}</span></p> :
      <form className="mt-4 space-y-3" onSubmit={(e) => { e.preventDefault(); void send(); }}>
        <fieldset><legend className="sr-only">Is it yours?</legend>
          {VERDICTS.map(([v, label]) => <label key={v} className="flex items-start gap-2 py-1.5"><input type="radio" name={`v-${r.grievance_id}`} className="mt-1 size-4 shrink-0" checked={verdict === v} onChange={() => setVerdict(v)} />{label}</label>)}
        </fieldset>
        {verdict && (<>
          <label className="block font-medium">What you found, or why<textarea className="field mt-1" rows={2} maxLength={1000} value={finding} onChange={(e) => setFinding(e.target.value)} /></label>
          <label className="block font-medium">Evidence (optional)<input className="field mt-1" maxLength={500} value={evidence} onChange={(e) => setEvidence(e.target.value)} /></label>
          {verdict !== "not_ours" && <label className="block font-medium">What you would do (optional)<input className="field mt-1" maxLength={500} value={action} onChange={(e) => setAction(e.target.value)} /></label>}
          {verdict !== "not_ours" && <label className="block font-medium">Must another department be done first? (optional)
            <select className="field mt-1" value={after} onChange={(e) => setAfter(e.target.value)}><option value="">No</option>{departments.filter((d) => !d.supervisor && d.account_id !== me).map((d) => <option key={d.account_id} value={d.account_id}>{d.name}</option>)}</select></label>}
          <button type="submit" className="btn btn-primary" disabled={busy || finding.trim().length < 5}>Send the answer</button>
        </>)}
      </form>}
      {error && <p role="alert" className="mt-3 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
    </li>
  );
}

/** Complaints of others the supervisor wants this department's opinion about. Each department answers for itself. */
export function AssessmentRequests({ me, version = 0, onChanged }: { me: string; version?: number; onChanged: () => void }) {
  const { data, failed, reload } = useLoad<AssessmentRequest[]>(() => api.assessmentRequests(), version);
  const [msg, setMsg] = useState(false);
  const [departments, setDepartments] = useState<Account[]>([]);
  useEffect(() => { api.accounts().then(setDepartments, () => {}); }, []);
  return (
    <section>
      <PageHead title="Is this your work?" note="The supervisor asks several departments at the same time. You see only your own answer." />
      {msg && <p role="status" className="mb-4 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">Your answer was sent to the supervisor.</p>}
      <ListState data={data} failed={failed} reload={() => void reload()} empty="No questions for your department.">
        <ul className="space-y-4">{(data ?? []).map((r) => <Request key={r.grievance_id} r={r} me={me} departments={departments} onDone={() => { setMsg(true); void reload(); onChanged(); }} />)}</ul>
      </ListState>
    </section>
  );
}
