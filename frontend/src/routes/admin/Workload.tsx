import { useEffect, useState } from "react";
import { api, type Workload as Row } from "../../api/client";

export function Workload() {
  const [rows, setRows] = useState<Row[]>([]);
  useEffect(() => { api.workload().then(setRows).catch(() => setRows([])); }, []);
  return (
    <section>
      <h2 className="mb-2 font-semibold">Officer workload</h2>
      <table className="w-full bg-white text-sm">
        <thead className="bg-slate-100 text-left"><tr><th className="p-2">Officer</th><th className="p-2">Dept</th><th className="p-2">Open / max</th></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.officer_id} className="border-t">
            <td className="p-2">{r.officer_id} <span className="text-slate-500">{r.name}</span></td>
            <td className="p-2">{r.department_id}</td>
            <td className={`p-2 ${r.open >= r.max_load ? "text-red-700" : ""}`}>{r.open} / {r.max_load}</td>
          </tr>))}
        </tbody>
      </table>
    </section>
  );
}
