import { useState } from "react";
import { api, type TaskRow } from "../../api/client";
import { TaskState } from "../../components/SolarSystem";
import { useLoad } from "../../utils/useLoad";
import { CaseLink, ListState, PageHead } from "./ui";

type Row = TaskRow & { transfers: number };
const VIEWS: { id: string; label: string; keep: (r: Row, me: string) => boolean }[] = [
  { id: "attention", label: "Needs attention", keep: (r) => r.status === "ESCALATED" || r.status === "PENDING" || (r.overdue && r.status !== "COMPLETED") },
  { id: "mine", label: "Mine", keep: (r, me) => r.officer_id === me || r.escalated_to === me },
  { id: "open", label: "Open", keep: (r) => r.status !== "COMPLETED" },
  { id: "all", label: "All", keep: () => true },
];
export const dueText = (iso: string) => new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "Asia/Kolkata" });

/** The work of every department on every open case. */
export function Departments({ onOpen, officer, own = false, version = 0 }: { onOpen: (id: string) => void; officer: string; own?: boolean; version?: number }) {
  const { data, failed, reload } = useLoad<Row[]>(() => api.allTasks(), version);
  const [view, setView] = useState("open");
  const rows = data && data.filter((r) => VIEWS.find((v) => v.id === view)!.keep(r, officer));
  return (
    <section>
      <PageHead title={own ? "My tasks" : "Department tasks"} note={own ? "Your part in cases of several departments. Open a case to start it or give it to a sub officer." : "What each department has to do on open cases. Escalated tasks come first."}>
        <div role="group" aria-label="Show" className="flex flex-wrap gap-2">
          {VIEWS.filter((v) => !own || v.id !== "mine").map((v) => (
            <button key={v.id} type="button" aria-pressed={view === v.id} onClick={() => setView(v.id)} className={`btn btn-sm ${view === v.id ? "btn-primary" : "btn-quiet"}`}>
              {v.label} {data ? data.filter((r) => v.keep(r, officer)).length : ""}
            </button>
          ))}
        </div>
      </PageHead>
      <ListState data={rows} failed={failed} reload={() => void reload()}
        empty={data?.length ? "Nothing here at the moment." : own ? "You have no department tasks. Cases given to you are under My grievances." : "No case has department tasks yet. A supervisor plans them inside a case."}>
        <ul className="space-y-3">
          {(rows ?? []).map((r) => (
            <li key={r.id} className={`sheet grid gap-x-8 gap-y-2 p-5 md:grid-cols-[1.4fr_1fr_1fr] ${r.status === "ESCALATED" ? "shadow-[inset_0_0_0_2px_var(--color-red-600)]" : ""}`}>
              <div className="min-w-0">
                <p className="font-semibold">{r.department_name.en}</p>
                <p className="break-words text-soft">{r.description ?? "Confidential"}</p>
                <p className="mt-1"><CaseLink id={r.grievance_id} onOpen={onOpen} /> <span className="text-soft">{r.kind === "field_verification" ? "inspection of the repair" : r.kind === "preventive_inspection" ? "inspection for the cause" : "task"} {r.number}{!r.mandatory && ", optional"}</span></p>
              </div>
              <div>
                <TaskState status={r.status} lang="en" />
                {r.waiting_for.length > 0 && <p className="mt-1">Waiting for {r.waiting_for.map((w) => w.department_name.en).join(", ")}</p>}
                {r.status === "ESCALATED" && <p className="mt-1">{r.escalated_to ?? "A senior officer"} decides{r.escalation_reason && `: ${r.escalation_reason}`}</p>}
              </div>
              <div>
                <p>{r.officer_name ? `${r.officer_name}, ${r.officer_id}` : r.officer_id ?? "Nobody yet"}</p>
                <p className={r.overdue && r.status !== "COMPLETED" ? "font-semibold text-red-600" : "text-soft"}>Due {dueText(r.due_at)}{r.overdue && r.status !== "COMPLETED" && ", overdue"}</p>
                {r.transfers > 0 && <p className="text-soft">Handed over {r.transfers} time{r.transfers > 1 && "s"}</p>}
              </div>
            </li>
          ))}
        </ul>
      </ListState>
    </section>
  );
}
