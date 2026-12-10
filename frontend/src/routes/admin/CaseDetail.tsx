import { useEffect, useState } from "react";
import { ApiError, api, type AuditLogEntry, type CaseFcaw, type CopilotReply, type GrievanceDetail, type WhyCardData } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { FcawBars } from "../../components/FcawBars";
import { WhyCard } from "../citizen/WhyCard";

export function CaseDetail({ id, onClose, demoMode = false }: { id: string; onClose: () => void; demoMode?: boolean }) {
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [f, setF] = useState<CaseFcaw | null>(null);
  const [why, setWhy] = useState<WhyCardData | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [reply, setReply] = useState<CopilotReply | null>(null);
  const [replyText, setReplyText] = useState("");
  const [copErr, setCopErr] = useState<string | null>(null);
  const [aiSuggestMsg, setAiSuggestMsg] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(() => {
    setReply(null); setReplyText(""); setCopErr(null); setAiSuggestMsg(null);
    api.grievance(id).then(setG).catch(() => setG(null));
    api.fcaw(id).then(setF).catch(() => setF(null));
    api.why(id).then(setWhy).catch(() => setWhy(null));
    api.auditLogs(200).then((all) => setLogs(all.filter((e) => e.record.record_id === id))).catch(() => setLogs([]));
  }, [id]);

  async function tryAiClose() {
    setAiSuggestMsg(null);
    try {
      const r = await api.aiSuggest(id, "close");
      setAiSuggestMsg({ ok: true, text: `${r.rule_id}: ${r.note}` });
    } catch (e) {
      setAiSuggestMsg({ ok: false, text: e instanceof ApiError ? e.message : "action refused" });
    }
  }

  async function draftReply() {
    setCopErr(null);
    try {
      const r = await api.copilotReply(id);
      setReply(r);
      setReplyText(r.draft_text);
    } catch (e) {
      setCopErr(e instanceof ApiError ? e.message : "copilot failed (select Login as officer first)");
    }
  }

  if (!g) return null;
  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-slate-900/40" role="dialog" aria-label={`Case ${g.grievance_id}`}>
      <section className="h-full w-full max-w-xl overflow-y-auto border-l-4 border-indigo-900 bg-white p-5 text-sm shadow-2xl">
        <div className="flex items-center justify-between border-b border-stone-200 pb-2">
          <h2 className="font-mono text-base font-bold text-indigo-950">{g.grievance_id}</h2>
          <button type="button" onClick={onClose} aria-label="Close drawer" className="rounded border px-2 py-0.5 text-xs">✕</button>
        </div>
        <p className="my-3 whitespace-pre-wrap rounded-lg bg-stone-50 p-2.5 text-slate-800">{g.description}</p>
        <p className="text-xs text-slate-600">
          Status <strong>{g.status}</strong> · {g.department_id ?? "—"} · officer {g.officer_id ?? "unassigned"} · due {new Date(g.due_at).toLocaleString()}
        </p>
        <p className="mt-1 text-xs">
          Priority <strong>{g.priority}</strong> ({g.priority_score.value?.toFixed(2) ?? "—"})<RecBadge text={g.priority_score.label} />
          {g.sensitive && (
            <span className="ml-2 rounded bg-violet-100 px-1.5 py-0.5 text-[10px] font-bold text-violet-900">
              🔒 Shield Mode
            </span>
          )}
        </p>

        {demoMode && (
          <div className="mt-3 rounded-lg border border-amber-300 bg-amber-50/70 p-2.5 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-1.5">
                <span className="font-semibold text-indigo-950">Policy gate check</span>
                <span className="rounded bg-amber-200 px-1.5 py-0.5 text-[10px] font-bold uppercase text-amber-950">demo</span>
              </div>
              <button
                type="button"
                onClick={() => void tryAiClose()}
                className="rounded bg-indigo-950 px-2.5 py-1 font-semibold text-white hover:bg-indigo-900"
              >
                AI suggests close
              </button>
            </div>
            {aiSuggestMsg && (
              <div role="alert" className={`mt-2 rounded border p-2 font-semibold ${aiSuggestMsg.ok ? "border-emerald-300 bg-emerald-50 text-emerald-900" : "border-red-400 bg-red-50 text-red-900"}`}>
                {aiSuggestMsg.ok ? aiSuggestMsg.text : `Refused — ${aiSuggestMsg.text}`}
              </div>
            )}
          </div>
        )}

        <div className="mt-3 space-y-2">
          <FcawBars title="Priority" result={f?.priority} />
          <FcawBars title="Delay risk" result={f?.delay_risk} />
          <FcawBars title="Routing confidence" result={f?.routing_confidence} />
          <FcawBars title="Closure risk" result={f?.closure_risk} />
        </div>

        {why && <WhyCard data={why} />}

        <div className="mt-3 rounded-lg border bg-stone-50 p-3">
          <div className="flex items-center justify-between">
            <span className="font-semibold text-indigo-950">Officer Copilot</span>
            <button type="button" onClick={() => void draftReply()} className="rounded-lg bg-indigo-900 px-2.5 py-1 text-xs font-medium text-white">
              Draft reply in citizen's language
            </button>
          </div>
          {reply && (
            <div className="mt-2">
              <div className="mb-1 flex items-center gap-2 text-xs text-slate-600">
                <span>Language: {reply.language} (not auto-sent)</span>
                <RecBadge text={reply.label} />
              </div>
              <textarea className="w-full rounded border bg-white p-2 text-xs" rows={3}
                value={replyText} onChange={(e) => setReplyText(e.target.value)} />
            </div>
          )}
          {copErr && <p className="mt-1 text-xs text-red-700">{copErr}</p>}
        </div>

        <h3 className="mt-4 text-xs font-bold uppercase tracking-wide text-slate-500">Timeline</h3>
        <ol className="mt-2 space-y-1.5 border-l-2 border-indigo-200 pl-3 text-xs">
          {g.history.map((h, i) => (
            <li key={i}>{h.from ?? "—"} → <strong>{h.to}</strong> ({h.actor}) {h.note}</li>
          ))}
        </ol>

        {logs.length > 0 && (
          <>
            <h3 className="mt-4 text-xs font-bold uppercase tracking-wide text-slate-500">Ledger entries ({logs.length})</h3>
            <ul className="mt-1 space-y-1 text-[11px] text-slate-600">
              {logs.map((e) => (
                <li key={e.seq} className="rounded border bg-stone-50 p-1.5">
                  <strong>#{e.seq} {e.record.actor}</strong> · {e.record.tool} · {e.record.decision}
                  {e.record.policy_rule ? ` [${e.record.policy_rule}]` : ""}
                </li>
              ))}
            </ul>
          </>
        )}
      </section>
    </div>
  );
}
