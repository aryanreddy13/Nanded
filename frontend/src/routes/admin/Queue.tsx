import { useEffect, useState } from "react";
import { api, type QueueRow } from "../../api/client";
import { RecBadge } from "../../components/Badge";

const fmt = (v: number | null | undefined) => (v == null ? "—" : v.toFixed(2));

export function Queue({ onOpen }: { onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<QueueRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => { api.queue().then(setRows).catch(() => setError("could not load queue")); }, []);
  return (
    <section>
      <h2 className="mb-2 font-semibold">Grievance queue</h2>
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse bg-white text-sm">
          <thead className="bg-slate-100 text-left">
            <tr>{["ID", "Category", "Priority", "Status", "AI summary", "Sentiment", "Policy gate", "Confidence"].map((h) => <th key={h} className="p-2">{h}</th>)}</tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.grievance_id} className="border-t hover:bg-slate-50">
                <td className="p-2"><button className="text-sky-700 underline" onClick={() => onOpen(r.grievance_id)}>{r.grievance_id}</button></td>
                <td className="p-2">{r.category_id ?? "uncategorised"}{r.sensitive && <span className="ml-1 text-violet-700">🛡</span>}</td>
                <td className="p-2">{r.priority} <span className="text-slate-500">{fmt(r.priority_score)}</span></td>
                <td className="p-2">{r.status}</td>
                <td className="p-2">{r.summary_en ?? (r.sensitive ? "hidden (Shield Mode)" : "—")}</td>
                <td className="p-2">{r.sentiment ?? "—"}</td>
                <td className="p-2 text-xs">{r.policy_reason ?? "—"}</td>
                <td className="p-2">{fmt(r.confidence.value)}<RecBadge text={r.confidence.label} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}
