import { useState } from "react";
import { api, type QueueRow } from "../../api/client";
import { Icon } from "../../components/Icon";
import { People } from "../../components/SameProblem";
import { useLoad } from "../../utils/useLoad";
import { ListState, PageHead, Priority, sentence, statusName } from "./ui";

const fmt = (v: number | null | undefined) => (v == null ? undefined : v.toFixed(2));

function slaCountdown(dueIso: string, status: string): { label: string; atRisk: boolean } {
  if (status === "CLOSED") return { label: "Done", atRisk: false };
  const diffMs = new Date(dueIso).getTime() - Date.now();
  const hrs = Math.round(Math.abs(diffMs) / 36e5);
  const d = Math.floor(hrs / 24);
  const h = hrs % 24;
  const span = d > 0 ? `${d}d ${h}h` : `${h}h`;
  if (diffMs < 0) return { label: `Overdue by ${span}`, atRisk: true };
  return { label: `Due in ${span}`, atRisk: diffMs <= 24 * 36e5 };
}

/** Both deadlines of a reopened case: the rework is what is worked on now, and the original one still counts. */
function deadlines(r: QueueRow): { label: string; atRisk: boolean }[] {
  if (!r.rework) return [slaCountdown(r.due_at, r.status)];
  const lower = (s: string) => s.charAt(0).toLowerCase() + s.slice(1);
  if (r.status === "CLOSED") return [{ label: r.original_status === "missed" ? "Done, original deadline missed" : "Done", atRisk: false }];
  const rework = slaCountdown(r.rework.due_at, r.status), original = slaCountdown(r.due_at, r.status);
  return [
    r.status === "PROVISIONALLY_CLOSED" ? { label: "Rework done, waiting for the citizen", atRisk: false } : { ...rework, label: `Rework ${lower(rework.label)}` },
    { ...original, label: `Original ${lower(original.label)}` },
  ];
}

export function Queue({ onOpen, version = 0 }: { onOpen: (id: string) => void; version?: number }) {
  const [byPeople, setByPeople] = useState(false);
  const { data, failed, reload } = useLoad<QueueRow[]>(() => (byPeople ? api.queue("people") : api.queue()), version * 2 + Number(byPeople));
  const rows = data ?? [];
  const [search, setSearch] = useState("");
  const [fStatus, setFStatus] = useState("");
  const [fPri, setFPri] = useState("");
  const [fDept, setFDept] = useState("");
  const [fTaluka, setFTaluka] = useState("");

  const statuses = Array.from(new Set(rows.map((r) => r.status))).sort();
  const pris = Array.from(new Set(rows.map((r) => r.priority))).sort();
  const depts = Array.from(new Set(rows.map((r) => r.department_id).filter(Boolean) as string[])).sort();
  const talukas = Array.from(new Set(rows.map((r) => r.taluka).filter(Boolean) as string[])).sort();

  const filtered = rows.filter((r) => {
    if (fStatus && r.status !== fStatus) return false;
    if (fPri && r.priority !== fPri) return false;
    if (fDept && r.department_id !== fDept) return false;
    if (fTaluka && r.taluka !== fTaluka) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      const hay = `${r.grievance_id} ${r.summary_en ?? ""} ${r.category_name ?? ""} ${r.department_name ?? ""} ${r.taluka ?? ""}`.toLowerCase();
      if (!hay.includes(q)) return false;
    }
    return true;
  });

  const deptName = (id: string) => rows.find((r) => r.department_id === id)?.department_name ?? id;
  const filtering = Boolean(search.trim() || fStatus || fPri || fDept || fTaluka);
  function clear() { setSearch(""); setFStatus(""); setFPri(""); setFDept(""); setFTaluka(""); }
  const newest = rows.filter((r) => r.handover?.waiting).length;
  const pick = "field field-sm w-full min-w-0 sm:w-auto sm:max-w-52";

  return (
    <section>
      <PageHead title="Grievance queue" note={data ? `${filtered.length} of ${rows.length} cases${newest ? `, ${newest} waiting to be accepted` : ""}` : undefined} />
      <div className="mb-4 grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
        <input type="search" aria-label="Search cases" placeholder="Search number, summary or place" value={search} onChange={(e) => setSearch(e.target.value)} className="field field-sm col-span-2 sm:w-72" />
        <select aria-label="Filter status" value={fStatus} onChange={(e) => setFStatus(e.target.value)} className={pick}>
          <option value="">All statuses</option>
          {statuses.map((s) => <option key={s} value={s}>{statusName(s)}</option>)}
        </select>
        <select aria-label="Filter priority" value={fPri} onChange={(e) => setFPri(e.target.value)} className={pick}>
          <option value="">All priorities</option>
          {pris.map((p) => <option key={p} value={p}>{sentence(p)}</option>)}
        </select>
        <select aria-label="Filter department" value={fDept} onChange={(e) => setFDept(e.target.value)} className={pick}>
          <option value="">All departments</option>
          {depts.map((d) => <option key={d} value={d}>{deptName(d)}</option>)}
        </select>
        <select aria-label="Filter taluka" value={fTaluka} onChange={(e) => setFTaluka(e.target.value)} className={pick}>
          <option value="">All talukas</option>
          {talukas.map((t) => <option key={t} value={t}>{t}</option>)}
        </select>
        <select aria-label="Sort cases" value={byPeople ? "people" : "newest"} onChange={(e) => setByPeople(e.target.value === "people")} className={pick}>
          <option value="newest">Newest first</option>
          <option value="people">Most people first</option>
        </select>
        {filtering && <button type="button" onClick={clear} className="link px-2">Clear filters</button>}
      </div>
      <ListState data={data && filtered} failed={failed} reload={() => void reload()} empty={filtering ? "No case matches these filters." : "No cases yet. New complaints appear here as soon as they are registered."}>
        <div className="sheet overflow-x-auto">
          <table className="block w-full text-left xl:table">
            <thead className="hidden xl:table-header-group">
              <tr className="border-b border-line text-xs text-soft">
                <th className="py-3 pr-4 pl-5 font-medium">Case</th>
                <th className="px-4 py-3 font-medium">Category and place</th>
                <th className="px-4 py-3 font-medium">Priority</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="py-3 pr-5 pl-4 font-medium">Checks, AI confidence (recommendation)</th>
              </tr>
            </thead>
            <tbody className="block xl:table-row-group">
              {filtered.map((r) => {
                const slas = deadlines(r);
                return (
                  <tr key={r.grievance_id} className="grid gap-2 border-b border-line p-4 align-top last:border-0 hover:bg-[#f7faf8] xl:table-row xl:p-0">
                    <td className="xl:w-[34%] xl:py-4 xl:pr-4 xl:pl-5">
                      <People n={r.people} lang="en" small />
                      <button type="button" className="link" onClick={() => onOpen(r.grievance_id)}>{r.grievance_id}</button>
                      {r.link_kind === "help" && <p className="mt-1 w-fit rounded-lg bg-red-tint px-2.5 py-1 text-xs font-semibold text-[#8f1c13]">Needs help personally, near {r.main_case_id}</p>}
                      {r.link_kind && r.link_kind !== "help" && <p className="mt-1 text-xs font-semibold text-road-deep">{r.link_kind === "still" ? "Still a problem at this place, belongs to" : "Same problem as"} {r.main_case_id}</p>}
                      {r.urgent && <p className="mt-1 w-fit rounded-lg bg-marigold-tint px-2.5 py-1 text-xs font-semibold">Citizen says urgent, answer needed</p>}
                      <p className="mt-0.5">{r.summary_en ?? (r.sensitive ? "Hidden (Shield Mode)" : "No summary")}</p>
                      <p className="mt-1 text-xs text-soft empty:hidden">
                        {[r.sentiment && `Tone: ${r.sentiment}`, r.incident_id && `Group ${r.incident_id}`,
                          r.possible_duplicates?.length ? `May repeat ${r.possible_duplicates.join(", ")}` : ""].filter(Boolean).join(". ")}
                      </p>
                      {r.open_alerts?.includes("recurrence") && <p className="mt-1 text-xs font-semibold text-road-deep">This problem keeps coming back here</p>}
                      {r.emergency && (
                        <p className="mt-2 flex w-fit gap-2 rounded-lg bg-red-600 px-2.5 py-1.5 text-xs font-semibold text-white">
                          <Icon name="alert" size={18} /><span>Emergency phrase detected - citizen shown 108/112</span>
                        </p>
                      )}
                    </td>
                    <td className="text-xs xl:px-4 xl:py-4">
                      <p className="flex items-start gap-1.5 font-semibold">
                        {r.sensitive && <span title="Sensitive case" className="text-road"><Icon name="shield" size={18} /></span>}
                        <span>{r.category_name ?? r.category_id ?? "Not categorised"}</span>
                      </p>
                      <p className="mt-0.5 text-soft">{[r.department_name ?? r.department_id, r.taluka].filter(Boolean).join(", ")}</p>
                    </td>
                    <td className="xl:px-4 xl:py-4"><Priority level={r.priority} score={fmt(r.priority_score)} title={r.priority_floor_reason ?? undefined} /></td>
                    <td className="xl:px-4 xl:py-4 xl:whitespace-nowrap">
                      <p className="whitespace-nowrap">{statusName(r.status)}</p>
                      {r.handover?.supervisor_decides ? <p className="text-xs font-semibold text-road-deep">The supervisor decides who has it</p> : r.handover?.waiting && <p className="text-xs font-semibold text-road-deep">Waiting for the department to accept</p>}
                      {slas.map((s) => <p key={s.label} className={`text-xs ${s.atRisk ? "font-semibold text-red-600" : "text-soft"}`}>{s.label}</p>)}
                      {r.status !== "CLOSED" && !slas.some((s) => /overdue/i.test(s.label)) && r.delay?.p_miss != null && r.delay.p_miss >= 0.3 && (
                        <p className="text-xs text-soft xl:max-w-44 xl:whitespace-normal">{Math.round(r.delay.p_miss * 100)}% chance of missing the deadline (recommendation)</p>
                      )}
                    </td>
                    <td className="text-xs xl:py-4 xl:pr-5 xl:pl-4">
                      <p>{r.policy_summary ?? r.policy_reason ?? "No checks recorded"}</p>
                      {r.confidence.value != null && <p className="text-soft">Confidence <span>{fmt(r.confidence.value)}</span></p>}
                      {(r.policy_reason || r.policy_details?.rule_id) && (
                        <details className="text-soft">
                          <summary className="w-fit cursor-pointer underline decoration-1 underline-offset-4">Rule</summary>
                          <div>{[r.policy_details?.rule_id ?? "ALLOW", r.policy_reason].filter(Boolean).join(": ")}</div>
                          {r.policy_details?.audit_summary && <div>Audit: {r.policy_details.audit_summary}</div>}
                        </details>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </ListState>
    </section>
  );
}
