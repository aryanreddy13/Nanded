import { useEffect, useState } from "react";
import { ApiError, api, type OfficerOverview } from "../../api/client";
import { TalukaMap } from "./TalukaMap";

interface Props {
  onOpen: (gid: string) => void;
  onNavigate: (tab: "unidentified" | "queue" | "departments" | "verification" | "hotspots") => void;
  version: number;
}

export function Overview({ onOpen, onNavigate, version }: Props) {
  const [data, setData] = useState<OfficerOverview | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    setErr(null);
    api.officerOverview().then(setData).catch((e) => setErr(e instanceof ApiError ? e.message : "The overview could not be loaded"));
  }, [version]);

  if (err) return <p role="alert" className="rounded-xl border border-red-300 bg-red-50 p-4 text-sm text-red-800">{err}</p>;
  if (!data) return <p className="text-sm text-soft">Loading workspace overview…</p>;

  const { officer, counts, priority_queue, recent_activity } = data;
  const isSup = officer.level >= 2;
  const cards: { label: string; value: number; target: "unidentified" | "queue" | "departments" | "verification" | "hotspots"; urgent?: boolean }[] = [
    { label: isSup ? "Open cases" : "Our open cases", value: counts.assigned_grievances, target: "queue" },
    ...(counts.waiting_to_accept === undefined ? [] : [{ label: isSup ? "Not accepted yet" : "Waiting for you to accept", value: counts.waiting_to_accept, target: "queue" as const, urgent: counts.waiting_to_accept > 0 }]),
    { label: isSup ? "Without a department" : "New or reopened", value: counts.new_attention, target: isSup ? "unidentified" : "queue", urgent: counts.new_attention > 0 },
    { label: "Pending tasks", value: counts.pending_tasks, target: "departments" },
    { label: "In-progress tasks", value: counts.in_progress_tasks, target: "departments" },
    { label: "Blocked tasks", value: counts.blocked_tasks, target: "departments", urgent: counts.blocked_tasks > 0 },
    { label: "Overdue tasks", value: counts.overdue_tasks, target: "departments", urgent: counts.overdue_tasks > 0 },
    { label: "Awaiting citizen", value: counts.awaiting_citizen_response, target: "queue" },
    { label: "Awaiting verification", value: counts.awaiting_verification, target: isSup ? "verification" : "queue", urgent: counts.awaiting_verification > 0 },
    ...(isSup ? [{ label: "Pending inspections", value: counts.pending_inspections, target: "hotspots" as const, urgent: counts.pending_inspections > 0 }] : []),
  ];

  return (
    <section className="space-y-6">
      <header className="rounded-2xl border border-line bg-white p-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-road">{officer.role}</p>
            <h1 className="mt-1 text-2xl font-bold">{officer.name}</h1>
            <p className="mt-1 text-xs text-soft">
              {officer.jurisdiction_talukas.slice(0, 6).join(", ")}
              {officer.jurisdiction_talukas.length > 6 ? ` +${officer.jurisdiction_talukas.length - 6} more` : ""}
            </p>
          </div>
          <span className="rounded-full bg-stone-100 px-3 py-1 text-xs font-medium text-soft">
            {new Date().toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" })}
          </span>
        </div>
      </header>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        {cards.map((c) => (
          <button
            key={c.label}
            type="button"
            onClick={() => onNavigate(c.target)}
            className={`rounded-xl border p-3.5 text-left transition hover:border-road ${c.urgent ? "border-red-300 bg-red-50/40" : "border-line bg-white"}`}
          >
            <p className="text-xs text-soft">{c.label}</p>
            <p className={`mt-1 text-2xl font-bold ${c.urgent ? "text-red-700" : ""}`}>{c.value}</p>
          </button>
        ))}
      </div>

      {isSup && !!officer.head_of_talukas?.length && <TalukaMap onOpen={onOpen} version={version} />}

      <div className={!isSup || officer.head_of_talukas?.length ? "space-y-6" : "grid gap-6 lg:grid-cols-[1.5fr_1fr]"}>
        {isSup && <div className="rounded-2xl border border-line bg-white p-4">
          <h2 className="mb-3 text-base font-bold">Priority grievances</h2>
          {priority_queue.length === 0 ? (
            <p className="text-sm text-soft">Nothing urgent right now.</p>
          ) : (
            <ul className="divide-y divide-line">
              {priority_queue.map((item, i) => (
                <li key={`${item.kind}-${item.grievance_id}-${i}`} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs">
                  <div className="min-w-0">
                    <button type="button" className="font-mono font-semibold text-road underline" onClick={() => onOpen(item.grievance_id)}>
                      {item.grievance_id}
                    </button>
                    <span className="ml-2 font-medium">{item.action}</span>
                    <p className="mt-0.5 text-soft">
                      {item.category_id ?? "—"} · {item.location ?? "—"} · {item.status}
                    </p>
                  </div>
                  <span className={`rounded-full px-2 py-0.5 font-semibold ${item.urgency <= 2 ? "bg-red-100 text-red-800" : "bg-amber-100 text-amber-900"}`}>
                    {item.priority}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>}

        <div className="rounded-2xl border border-line bg-white p-4">
          <h2 className="mb-3 text-base font-bold">Recent activity</h2>
          {recent_activity.length === 0 ? (
            <p className="text-sm text-soft">No recent activity.</p>
          ) : (
            <ul className="space-y-2.5 text-xs">
              {recent_activity.map((ev, i) => (
                <li key={`${ev.grievance_id}-${i}`} className="border-b border-line/60 pb-2 last:border-0">
                  <div className="flex items-center justify-between gap-2">
                    <button type="button" className="font-mono font-semibold text-road underline" onClick={() => onOpen(ev.grievance_id)}>
                      {ev.grievance_id}
                    </button>
                    <span className="text-soft">{new Date(ev.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</span>
                  </div>
                  <p className="mt-0.5"><strong>{ev.to_status}</strong> ({ev.actor}) {ev.note ? `— ${ev.note}` : ""}</p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>
    </section>
  );
}
