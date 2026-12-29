import { useEffect, useState } from "react";
import { ApiError, api, type ReviewItem } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { FcawBars, type FcawResult } from "../../components/FcawBars";
import { useLoad } from "../../utils/useLoad";
import { AssignForm } from "./AssignForm";
import { ClosureReports } from "./ClosureReports";
import { CaseLink, ListState, PageHead, sentence } from "./ui";

interface Fcaw { score: number; contributions?: Record<string, number> }

function plainReason(item: ReviewItem): string {
  const r = item.reason.toLowerCase();
  if (item.kind === "sensitive") return "Held in Shield Mode: sensitive case requires human review";
  if (item.kind === "dup") return "Possible duplicate: human confirmation needed before linking";
  if (item.kind === "reassign") return "Workload check: supervisor approval needed to reassign";
  if (item.kind === "supervisor") return "Needs supervisor: no eligible officer or outside jurisdiction";
  if (item.kind === "closure") return "Closure verification: senior officer review required";
  if (r.includes("disagree")) return "Needs review: AI checks disagree on category or routing";
  return item.reason || "Needs human review";
}

function DupPair({ item, onOpen }: { item: ReviewItem; onOpen?: (id: string) => void }) {
  const p = item.payload as { candidate_id?: string; fcaw?: Fcaw };
  const [texts, setTexts] = useState<Record<string, string>>({});
  useEffect(() => {
    const ids = [item.grievance_id, p.candidate_id].filter(Boolean) as string[];
    Promise.all(ids.map((id) => api.grievance(id, true).then((g) => [id, g.description] as const).catch(() => [id, "(unavailable)"] as const)))
      .then((pairs) => setTexts(Object.fromEntries(pairs)));
  }, [item.grievance_id, p.candidate_id]);
  return (
    <div className="mt-4">
      <div className="grid gap-3 md:grid-cols-2">
        {[item.grievance_id, p.candidate_id ?? ""].map((id) => (
          <div key={id} className="rounded-xl bg-ground p-4">
            <CaseLink id={id} onOpen={onOpen} />
            <p className="mt-1">{texts[id] ?? "Loading"}</p>
          </div>
        ))}
      </div>
      {p.fcaw && (
        <p className="mt-3">
          Likeness <strong>{p.fcaw.score.toFixed(2)}</strong><RecBadge />
          {p.fcaw.contributions && (
            <span className="ml-2 text-soft">
              {Object.entries(p.fcaw.contributions).map(([k, v]) => `${k} ${v.toFixed(2)}`).join(", ")}
            </span>
          )}
        </p>
      )}
    </div>
  );
}

function ReassignPicker({
  item,
  disabled,
  disabledReason,
  onDecide,
}: {
  item: ReviewItem;
  disabled: boolean;
  disabledReason?: string;
  onDecide: (officer: string) => void;
}) {
  const options = ((item.payload as { eligible_officers?: string[] }).eligible_officers) ?? [];
  const [officer, setOfficer] = useState(options[0] ?? "");
  return (
    <div className="mt-4 flex flex-wrap items-end gap-3">
      <label className="font-medium">Reassign to
        <select aria-label="Reassign to" className="field mt-1" value={officer} onChange={(e) => setOfficer(e.target.value)}>
          {options.map((o) => <option key={o} value={o}>{o}</option>)}
        </select>
      </label>
      <button type="button" title={disabled ? disabledReason : undefined} className="btn btn-primary" disabled={disabled || !officer} onClick={() => onDecide(officer)}>
        Reassign
      </button>
      <span className="basis-full text-xs text-soft">Your approval is recorded as the supervisor sign-off.</span>
    </div>
  );
}

/** Approving gives the case to somebody, so without a suggested or current officer one has to be chosen. */
const needsOfficer = (i: ReviewItem) => ["supervisor", "low_confidence", "sensitive"].includes(i.kind)
  && !i.grievance?.officer_id && !(i.payload as { route?: { officer_id?: string } } | null)?.route?.officer_id;

const KIND: Record<string, string> = {
  dup: "Duplicate", low_confidence: "Low confidence", closure: "Closure", supervisor: "Supervisor", reassign: "Reassignment", sensitive: "Sensitive",
};
const DECIDED = { approve: "Approved", reject: "Suggestion rejected", request_info: "More information requested" };

export function ReviewQueue({
  onOpen,
  currentUser = "",
  currentLevel = 0,
  version = 0,
  onDecided,
}: {
  onOpen?: (id: string) => void;
  currentUser?: string;
  currentLevel?: number;
  version?: number;
  onDecided?: () => void;
}) {
  const { data, failed, reload } = useLoad<ReviewItem[]>(() => api.reviewQueue(), version);
  const items = data ?? [];
  const [msg, setMsg] = useState<string | null>(null);
  const [errToast, setErrToast] = useState<string | null>(null);

  async function decide(item: ReviewItem, decision: "approve" | "reject" | "request_info", officer?: string, category?: string) {
    setErrToast(null);
    setMsg(null);
    const body = officer ? { decision, officer_id: officer, ...(category ? { category_id: category } : {}) } : { decision };
    try {
      await api.decide(item.id, body);
      setMsg(`${DECIDED[decision]}: ${item.grievance_id}${officer ? `, assigned to ${officer}` : ""}`);
      void reload();
      onDecided?.();
    } catch (e) {
      setErrToast(e instanceof ApiError ? e.message : "the server could not be reached. Try again.");
    }
  }

  return (
    <section>
      <PageHead title="Human review" note="AI is unsure about these, or a rule sends them to a person. Your decision goes on the audit ledger." />
      {!currentUser && <div role="status" className="mb-4 rounded-xl bg-marigold-tint p-4 font-medium">Log in to act</div>}
      {errToast && <div role="alert" className="mb-4 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">Action refused: {errToast}</div>}
      {msg && <p role="status" className="mb-4 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{msg}</p>}
      <ListState data={data} failed={failed} reload={() => void reload()} empty="Nothing is waiting for review.">
        <ul className="space-y-3">
          {items.map((i) => {
            const needsSup = ["supervisor", "reassign", "closure"].includes(i.kind);
            const supBlocked = needsSup && currentLevel < 2;
            const disabled = !currentUser || supBlocked;
            const noOwner = needsOfficer(i);
            const tip = !currentUser ? "Log in to act" : (supBlocked ? "Requires a supervisor (L2)" : undefined);

            return (
              <li key={i.id} className="sheet p-5 md:p-6">
                <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
                  <CaseLink id={i.grievance_id} onOpen={(id) => onOpen?.(id)} />
                  <span className="text-soft">{KIND[i.kind] ?? sentence(i.kind)}{needsSup && ", requires supervisor"}</span>
                </div>
                <p className="mt-1 text-base font-semibold first-letter:uppercase">{plainReason(i)}</p>
                {i.state === "info_requested" && <p className="mt-2 w-fit rounded-lg bg-marigold-tint px-3 py-1.5 font-medium">Waiting for more information{i.asked_by && `, asked by ${i.asked_by}`}. It stays here until someone decides.</p>}
                {i.reason && i.reason !== plainReason(i) && <p className="text-soft">Recorded reason: {i.reason}</p>}
                {i.kind === "dup" && <DupPair item={i} onOpen={onOpen} />}
                {i.kind === "reassign" && (
                  <ReassignPicker item={i} disabled={disabled} disabledReason={tip} onDecide={(o) => decide(i, "approve", o)} />
                )}
                {i.kind === "closure" && <ClosureReports id={i.grievance_id} latest />}
                {i.kind === "closure" && <div className="mt-4"><FcawBars title="Closure risk" result={(i.payload as { fcaw?: FcawResult }).fcaw} /></div>}
                {noOwner && (
                  <div className="mt-4 max-w-xl">
                    <AssignForm id={i.grievance_id} category={i.grievance?.category_id ?? null} disabled={disabled} action="Approve and assign" onAssign={(o, c) => void decide(i, "approve", o, c)} />
                  </div>
                )}
                <div className="mt-4 flex flex-wrap gap-2.5">
                  {i.kind !== "reassign" && !noOwner && (
                    <button type="button" disabled={disabled} title={tip} className="btn btn-primary" onClick={() => decide(i, "approve")}>
                      {i.kind === "dup" ? "Link to incident" : "Approve"}
                    </button>
                  )}
                  <button type="button" disabled={disabled} title={tip} className="btn btn-quiet" onClick={() => decide(i, "reject")}>{i.kind === "closure" ? "Not fixed" : "Reject suggestion"}</button>
                  {i.state !== "info_requested" && <button type="button" disabled={disabled} title={tip} className="btn btn-quiet" onClick={() => decide(i, "request_info")}>Request info</button>}
                </div>
              </li>
            );
          })}
        </ul>
      </ListState>
    </section>
  );
}
