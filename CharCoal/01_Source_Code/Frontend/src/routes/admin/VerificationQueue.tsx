import { useState } from "react";
import { api, type VerificationQueueData, type VerificationQueueItem } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { useLoad } from "../../utils/useLoad";
import { VerificationActions, when } from "./VerificationPanel";
import { CaseLink, ListState, PageHead, Priority, sentence } from "./ui";

const GROUPS: [keyof Omit<VerificationQueueData, "officer_stats" | "label">, string][] = [
  ["unresponsive", "The citizen did not answer"], ["flagged", "The evidence raised a question"], ["insufficient", "Not enough evidence"],
  ["verification_required", "A person has to verify"], ["pending_field", "Inspection under way"], ["more_evidence", "Waiting for better evidence"],
  ["awaiting_citizen", "Waiting for the citizen"], ["disputed", "Not accepted, being repaired again"],
];

/** Every reported repair that is not settled, once each, by what it waits for. */
export function VerificationQueue({ onOpen, version, onChanged }: { onOpen: (id: string) => void; version: number; onChanged: () => void }) {
  const { data, failed, reload } = useLoad<VerificationQueueData>(() => api.verificationQueue(), version);
  const [done, setDone] = useState<string | null>(null);
  const groups = GROUPS.map(([key, title]) => ({ key, title, items: (data?.[key] ?? []) as VerificationQueueItem[] })).filter((g) => g.items.length);
  return (
    <section>
      <PageHead title="Verification of repairs" note="Every report goes to the citizen, who approves or refuses the work. You decide only when no citizen answers; silence never closes a case. The evidence check only points things out." />
      {done && <p role="status" className="mb-4 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{done}</p>}
      <ListState data={data && groups} failed={failed} reload={() => void reload()} empty="No reported repair is waiting.">
        <div className="space-y-8">
          {groups.map((g) => (
            <section key={g.key} aria-label={g.title}>
              <h3 className="mb-2 text-base font-bold">{g.title} ({g.items.length})</h3>
              <ul className="space-y-3">
                {g.items.map((i) => (
                  <li key={i.cycle_id} className="sheet p-5">
                    <div className="flex flex-wrap items-baseline gap-x-5 gap-y-1">
                      <CaseLink id={i.grievance_id} people={i.people} onOpen={onOpen} /><Priority level={i.priority ?? "MEDIUM"} /><span className="font-medium">{sentence(i.state)}</span>
                    </div>
                    <p className="mt-1 text-soft">{[`Repair ${i.number}`, i.officer_id, `reported ${when(i.opened_at)}`, i.reminders_sent > 0 && `${i.reminders_sent} reminders`, i.sensitive && "protected"].filter(Boolean).join(", ")}</p>
                    {i.result && <p>Evidence check: {sentence(i.result)}<RecBadge text={data!.label} /></p>}
                    {/* who can inspect depends on the case, so that is chosen inside it */}
                    <VerificationActions id={i.grievance_id} can={i.can.filter((a) => a !== "inspect" && a !== "outcome")} onDone={(said) => { setDone(`${i.grievance_id}: ${said}`); void reload(); onChanged(); }} />
                    {i.can.includes("inspect") && <button type="button" className="link mt-2" onClick={() => onOpen(i.grievance_id)}>Open the case to see the photos or send somebody to look</button>}
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </ListState>
      {!!data?.officer_stats.length && (
        <section className="mt-10">
          <h3 className="mb-2 text-base font-bold">Reported repairs by department<RecBadge text={data.label} /></h3>
          <div className="sheet overflow-x-auto">
            <table className="w-full text-left">
              <thead><tr className="border-b border-line text-xs text-soft">{["Department", "Reported", "Accepted", "Not accepted", "Flagged"].map((h) => <th key={h} className="px-5 py-3 font-medium">{h}</th>)}</tr></thead>
              <tbody>{data.officer_stats.map((s) => <tr key={s.officer_id} className="border-b border-line last:border-0">{[s.officer_id, s.submitted, s.confirmed, s.rejected, s.flagged].map((v, i) => <td key={i} className="px-5 py-3">{v}</td>)}</tr>)}</tbody>
            </table>
          </div>
        </section>
      )}
    </section>
  );
}
