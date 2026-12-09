import { useEffect, useState } from "react";
import { api, type GrievanceDetail } from "../../api/client";
import { RecBadge } from "../../components/Badge";

export function CaseDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const [g, setG] = useState<GrievanceDetail | null>(null);
  useEffect(() => { api.grievance(id).then(setG).catch(() => setG(null)); }, [id]);
  if (!g) return null;
  return (
    <section className="rounded border bg-white p-3 text-sm">
      <div className="flex justify-between"><h2 className="font-semibold">{g.grievance_id}</h2><button onClick={onClose}>✕</button></div>
      <p className="my-2 whitespace-pre-wrap">{g.description}</p>
      <p>Status {g.status} · {g.department_id ?? "—"} · officer {g.officer_id ?? "unassigned"} · due {new Date(g.due_at).toLocaleString()}</p>
      <p>Priority {g.priority} ({g.priority_score.value?.toFixed(2) ?? "—"})<RecBadge text={g.priority_score.label} /></p>
      <ol className="mt-2 list-decimal pl-5">{g.history.map((h, i) => <li key={i}>{h.from ?? "—"} → {h.to} ({h.actor}) {h.note}</li>)}</ol>
    </section>
  );
}
