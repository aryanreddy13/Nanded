import { useEffect, useState } from "react";
import { api, type Head, type Verify } from "../../api/client";
import { Icon } from "../../components/Icon";
import { PageHead } from "./ui";

export function Ledger() {
  const [head, setHead] = useState<Head | null>(null);
  const [result, setResult] = useState<Verify | null>(null);
  const [failed, setFailed] = useState(false);
  const [copied, setCopied] = useState(false);
  useEffect(() => { api.head().then(setHead).catch(() => setHead(null)); }, []);

  async function copyHash() {
    if (!head) return;
    try { await navigator.clipboard.writeText(head.hash); setCopied(true); setTimeout(() => setCopied(false), 1500); } catch { /* the full code is in the tooltip */ }
  }

  function verify() {
    setFailed(false);
    api.verify().then(setResult).catch(() => { setResult(null); setFailed(true); });
  }

  return (
    <section>
      <PageHead title="Audit ledger" note="Every AI and officer action, each entry sealed to the one before it. If an entry is changed later, the check below finds it." />
      <div className="sheet p-5 md:p-7">
        {head && (
          <dl className="grid gap-5 sm:grid-cols-3">
            <div><dt className="text-xs text-soft">Latest entry</dt><dd className="text-[1.375rem] leading-tight font-bold">{head.seq}</dd></div>
            <div><dt className="text-xs text-soft">Date</dt><dd className="font-medium">{head.date}</dd></div>
            <div>
              <dt className="text-xs text-soft">Seal</dt>
              <dd className="flex flex-wrap items-center gap-3">
                <code className="font-mono text-xs" title={head.hash}>
                  {head.hash.length > 20 ? `${head.hash.slice(0, 16)}…${head.hash.slice(-6)}` : head.hash}
                </code>
                <button type="button" onClick={() => void copyHash()} className="btn btn-quiet btn-sm"><Icon name={copied ? "check" : "copy"} size={18} />{copied ? "Copied" : "Copy"}</button>
              </dd>
            </div>
          </dl>
        )}
        <button type="button" className="btn btn-primary mt-6" onClick={verify}>Verify chain</button>
        {failed && <p role="alert" className="mt-5 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">The check could not run. Try again.</p>}
        {result && (result.ok
          ? <p role="status" className="mt-5 flex gap-2.5 rounded-xl bg-road-tint p-4 font-semibold text-road-deep"><Icon name="check" /><span>Chain intact ({result.checked} entries checked)</span></p>
          : <p role="status" className="mt-5 flex gap-2.5 rounded-xl bg-red-600 p-4 font-semibold text-white"><Icon name="alert" /><span>Chain broken at seq {result.first_broken_seq} ({result.checked} checked)</span></p>)}
      </div>
    </section>
  );
}
