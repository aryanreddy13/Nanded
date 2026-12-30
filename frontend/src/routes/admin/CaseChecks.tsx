import { useEffect, useState } from "react";
import { ApiError, api, type CaseCheck, type FirstResponse } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { statusName } from "./ui";

const NAME: Record<CaseCheck["kind"], string> = { classification: "Type of problem", priority: "Priority", location: "Place", duplicates: "Similar reports", assignment: "Department" };
const time = (at: string) => new Date(at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });
const names = (v: unknown) => (Array.isArray(v) ? v.map((x: { name?: string; grievance_id?: string }) => x.name ?? x.grievance_id).join(", ") : "");

function found(c: CaseCheck): string {
  const r = c.result;
  if (!r) return "Done";
  if (r.waiting) return "Waits until the type of problem is known";
  if (c.kind === "classification") return r.uncategorised ? `Fits no category.${names(r.suggestions) ? ` The AI thinks of: ${names(r.suggestions)}` : ""}` : `${r.name}${typeof r.confidence === "number" ? `, ${Math.round(r.confidence * 100)}% sure` : ""}`;
  if (c.kind === "priority") return `${r.level}, ${r.score} of 100 points`;
  if (c.kind === "location") return [r.in_area ? "Inside the area" : "The place needs a check", names(r.assets), r.open_nearby ? `${r.open_nearby} more open here` : ""].filter(Boolean).join(". ");
  if (c.kind === "duplicates") return [names(r.possible) ? `Perhaps the same as ${names(r.possible)}. A person decides` : "No other report of the same problem", r.earlier_incidents ? `${r.earlier_incidents} earlier problems of this kind here` : ""].filter(Boolean).join(". ");
  return [r.officer_id ? "Sent to" : statusName(String(r.status)), r.officer_id ? r.department_name ?? r.department_id : ""].filter(Boolean).join(" ");
}

/** The checks that ran side by side after the complaint was saved, and whether a person has answered in time. */
export function CaseChecks({ id, checks, first, supervisor, onChanged }: { id: string; checks: CaseCheck[]; first?: FirstResponse | null; supervisor: boolean; onChanged: () => void }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const open = checks.some((c) => c.state === "queued" || c.state === "running");
  useEffect(() => {
    if (!open) return;
    const timer = setTimeout(onChanged, 3000);
    return () => clearTimeout(timer);
  });

  async function again(kind: CaseCheck["kind"]) {
    setBusy(true);
    setErr(null);
    try { await api.retryCheck(id, kind); onChanged(); }
    catch (e) { setErr(e instanceof ApiError ? e.message : "The check could not be started. Try again."); }
    finally { setBusy(false); }
  }

  return (
    <section aria-label="Automatic checks" className="mt-6 rounded-2xl bg-ground p-5">
      {first && (
        <p className={first.status === "missed" || first.status === "answered_late" ? "font-semibold text-red-600" : "font-medium"}>
          {first.status === "missed" ? `No person had answered by ${time(first.due_at)}. The case was handed up.`
            : first.responded_at ? `A person answered on ${time(first.responded_at)}${first.status === "answered_late" ? `, after the limit of ${time(first.due_at)}` : ""}.`
              : `A person has to answer by ${time(first.due_at)}.`}
        </p>
      )}
      {checks.length > 0 && (
        <>
          <h3 className={`text-base font-bold ${first ? "mt-4" : ""}`}>Automatic checks<RecBadge text="recommendation" /></h3>
          <dl className="mt-2 space-y-2">
            {checks.map((c) => (
              <div key={c.kind} className="grid gap-x-4 sm:grid-cols-[8.5rem_1fr]">
                <dt className="text-soft">{NAME[c.kind]}</dt>
                <dd className="font-medium">
                  {c.state === "done" ? found(c) : c.state === "running" ? "In progress" : c.state === "queued" ? "Waiting" : "Failed after several attempts. The other checks go on."}
                  {c.state === "failed" && supervisor && <button type="button" disabled={busy} onClick={() => void again(c.kind)} aria-label={`Try again: ${NAME[c.kind]}`} className="btn btn-quiet btn-sm ml-3">Try again</button>}
                </dd>
              </div>
            ))}
          </dl>
        </>
      )}
      {err && <p role="alert" className="mt-2 font-medium text-red-600">{err}</p>}
    </section>
  );
}
