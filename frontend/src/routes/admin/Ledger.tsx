import { useEffect, useState } from "react";
import { api, type Head, type Verify } from "../../api/client";

export function Ledger() {
  const [head, setHead] = useState<Head | null>(null);
  const [result, setResult] = useState<Verify | null>(null);
  const [copied, setCopied] = useState(false);
  useEffect(() => { api.head().then(setHead).catch(() => setHead(null)); }, []);

  async function copyHash() {
    if (!head) return;
    await navigator.clipboard?.writeText(head.hash).catch(() => {});
    setCopied(true);
    setTimeout(() => setCopied(false), 1500);
  }

  return (
    <section className="rounded-xl border border-stone-200 bg-white p-4 shadow-sm">
      <h2 className="mb-2 font-bold text-indigo-950">Audit ledger</h2>
      {head && (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>Chain head {head.date}, seq {head.seq}:</span>
          <code className="rounded bg-stone-100 px-2 py-0.5 font-mono text-xs" title={head.hash}>
            {head.hash.length > 20 ? `${head.hash.slice(0, 16)}…${head.hash.slice(-6)}` : head.hash}
          </code>
          <button type="button" onClick={() => void copyHash()} className="rounded border px-2 py-0.5 text-xs hover:bg-stone-50">
            {copied ? "Copied" : "Copy"}
          </button>
        </div>
      )}
      <button className="mt-3 rounded-lg bg-indigo-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-indigo-800" onClick={() => api.verify().then(setResult)}>
        Verify chain
      </button>
      {result && (result.ok
        ? <p className="mt-2 text-sm text-emerald-700">Chain intact ({result.checked} entries checked)</p>
        : <p className="mt-2 text-sm text-red-700">Chain broken at seq {result.first_broken_seq} ({result.checked} checked)</p>)}
    </section>
  );
}
