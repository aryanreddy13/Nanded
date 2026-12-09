import { useEffect, useState } from "react";
import { api, type Head, type Verify } from "../../api/client";

export function Ledger() {
  const [head, setHead] = useState<Head | null>(null);
  const [result, setResult] = useState<Verify | null>(null);
  useEffect(() => { api.head().then(setHead).catch(() => setHead(null)); }, []);
  return (
    <section className="rounded border bg-white p-3">
      <h2 className="mb-1 font-semibold">Audit ledger</h2>
      {head && <p className="text-sm">Chain head {head.date}, seq {head.seq}: <code className="break-all font-mono text-xs">{head.hash}</code></p>}
      <button className="mt-2 rounded bg-slate-800 px-3 py-1 text-sm text-white" onClick={() => api.verify().then(setResult)}>Verify chain</button>
      {result && (result.ok
        ? <p className="mt-2 text-sm text-emerald-700">Chain intact ({result.checked} entries checked)</p>
        : <p className="mt-2 text-sm text-red-700">Chain broken at seq {result.first_broken_seq} ({result.checked} checked)</p>)}
    </section>
  );
}
