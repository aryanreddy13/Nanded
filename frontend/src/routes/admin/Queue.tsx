import { useEffect, useState } from "react";
import { api, type QueueRow } from "../../api/client";
import { RecBadge } from "../../components/Badge";

const fmt = (v: number | null | undefined) => (v == null ? "—" : v.toFixed(2));

const PRI_PILL: Record<string, string> = {
  CRITICAL: "bg-red-100 text-red-900 border-red-300",
  HIGH: "bg-orange-100 text-orange-900 border-orange-300",
  MEDIUM: "bg-amber-100 text-amber-900 border-amber-300",
  LOW: "bg-emerald-100 text-emerald-900 border-emerald-300",
};

const ST_CHIP: Record<string, string> = {
  HUMAN_REVIEW: "bg-amber-100 text-amber-900",
  ASSIGNED: "bg-sky-100 text-sky-900",
  IN_PROGRESS: "bg-indigo-100 text-indigo-900",
  PROVISIONALLY_CLOSED: "bg-teal-100 text-teal-900",
  CLOSED: "bg-emerald-100 text-emerald-900",
  REOPENED: "bg-red-100 text-red-900",
};

function slaCountdown(dueIso: string, status: string): { label: string; atRisk: boolean } {
  if (status === "CLOSED") return { label: "closed", atRisk: false };
  const diffMs = new Date(dueIso).getTime() - Date.now();
  const hrs = Math.round(Math.abs(diffMs) / 36e5);
  const d = Math.floor(hrs / 24);
  const h = hrs % 24;
  const span = d > 0 ? `${d}d ${h}h` : `${h}h`;
  if (diffMs < 0) return { label: `overdue ${span}`, atRisk: true };
  return { label: `due in ${span}`, atRisk: diffMs <= 24 * 36e5 };
}

export function Queue({ onOpen }: { onOpen: (id: string) => void }) {
  const [rows, setRows] = useState<QueueRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [fStatus, setFStatus] = useState("");
  const [fPri, setFPri] = useState("");
  const [fDept, setFDept] = useState("");
  const [fTaluka, setFTaluka] = useState("");

  useEffect(() => { api.queue().then(setRows).catch(() => setError("could not load queue")); }, []);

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

  return (
    <section className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-bold text-indigo-950">Grievance queue ({filtered.length})</h2>
        <div className="flex flex-wrap gap-2 text-xs">
          <input type="search" placeholder="Search ID, summary, place…" value={search} onChange={(e) => setSearch(e.target.value)}
            className="rounded-lg border border-stone-200 px-2.5 py-1" />
          <select aria-label="Filter status" value={fStatus} onChange={(e) => setFStatus(e.target.value)} className="rounded-lg border border-stone-200 px-2 py-1">
            <option value="">All statuses</option>
            {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
          </select>
          <select aria-label="Filter priority" value={fPri} onChange={(e) => setFPri(e.target.value)} className="rounded-lg border border-stone-200 px-2 py-1">
            <option value="">All priorities</option>
            {pris.map((p) => <option key={p} value={p}>{p}</option>)}
          </select>
          <select aria-label="Filter department" value={fDept} onChange={(e) => setFDept(e.target.value)} className="rounded-lg border border-stone-200 px-2 py-1">
            <option value="">All depts</option>
            {depts.map((d) => <option key={d} value={d}>{d}</option>)}
          </select>
          <select aria-label="Filter taluka" value={fTaluka} onChange={(e) => setFTaluka(e.target.value)} className="rounded-lg border border-stone-200 px-2 py-1">
            <option value="">All talukas</option>
            {talukas.map((t) => <option key={t} value={t}>{t}</option>)}
          </select>
        </div>
      </div>
      {error && <p className="text-sm text-red-700">{error}</p>}
      <div className="overflow-x-auto">
        <table className="w-full border-collapse text-sm">
          <thead className="bg-stone-100 text-left text-xs uppercase tracking-wide text-slate-600">
            <tr>{["ID", "Category / Dept", "Priority", "Status / SLA", "AI summary", "Sentiment", "Policy gate", "Confidence"].map((h) => <th key={h} className="p-2">{h}</th>)}</tr>
          </thead>
          <tbody>
            {filtered.map((r) => {
              const sla = slaCountdown(r.due_at, r.status);
              return (
                <tr key={r.grievance_id} className={`border-t hover:bg-stone-50 ${r.emergency ? "bg-red-50/60" : ""}`}>
                  <td className="p-2 align-top">
                    <button className="font-mono font-semibold text-indigo-800 underline" onClick={() => onOpen(r.grievance_id)}>{r.grievance_id}</button>
                    {r.emergency && (
                      <div className="mt-1 rounded bg-red-600 px-1.5 py-0.5 text-[10px] font-bold text-white">
                        Emergency phrase detected - citizen shown 108/112
                      </div>
                    )}
                  </td>
                  <td className="p-2 align-top text-xs">
                    <div className="font-medium">
                      {r.category_id ?? "uncategorised"} {r.category_name ? `· ${r.category_name}` : ""}
                      {r.sensitive && (
                        <span className="ml-1 inline-flex items-center gap-0.5 rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-bold text-violet-900" title="Shield Mode">
                          🔒 Shield
                        </span>
                      )}
                    </div>
                    <div className="text-slate-500">
                      {r.department_id ?? "—"} {r.department_name ? `· ${r.department_name}` : ""} · {r.taluka ?? "—"}
                    </div>
                  </td>
                  <td className="p-2 align-top">
                    <span
                      title={r.priority_floor_reason ?? undefined}
                      className={`inline-block rounded-full border px-2 py-0.5 text-xs font-semibold ${PRI_PILL[r.priority] ?? PRI_PILL.LOW}`}
                    >
                      {r.priority} {fmt(r.priority_score)}
                    </span>
                  </td>
                  <td className="p-2 align-top text-xs">
                    <span className={`inline-block rounded-full px-2 py-0.5 font-semibold ${ST_CHIP[r.status] ?? "bg-slate-100"}`}>{r.status}</span>
                    <div className={`mt-1 font-medium ${sla.atRisk ? "text-red-700" : "text-slate-500"}`}>{sla.label}</div>
                  </td>
                  <td className="p-2 align-top text-xs">{r.summary_en ?? (r.sensitive ? "hidden (Shield Mode)" : "—")}</td>
                  <td className="p-2 align-top text-xs">{r.sentiment ?? "—"}</td>
                  <td className="p-2 align-top text-xs">
                    <div>{r.policy_summary ?? r.policy_reason ?? "—"}</div>
                    {(r.policy_reason || r.policy_details?.rule_id) && (
                      <details className="mt-0.5 text-[11px] text-slate-500">
                        <summary className="cursor-pointer underline">details</summary>
                        <div>Rule: {r.policy_details?.rule_id ?? "ALLOW"} · {r.policy_reason ?? ""}</div>
                        {r.policy_details?.audit_summary && <div>Audit: {r.policy_details.audit_summary}</div>}
                      </details>
                    )}
                  </td>
                  <td className="p-2 align-top text-xs">{fmt(r.confidence.value)}<RecBadge text={r.confidence.label} /></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </section>
  );
}
