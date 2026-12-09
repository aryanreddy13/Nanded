import { useEffect, useState } from "react";
import { ApiError, api, type CaseFcaw, type CopilotReply, type GrievanceDetail } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { FcawBars } from "../../components/FcawBars";

export function CaseDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [f, setF] = useState<CaseFcaw | null>(null);
  const [reply, setReply] = useState<CopilotReply | null>(null);
  const [replyText, setReplyText] = useState("");
  const [copErr, setCopErr] = useState<string | null>(null);

  useEffect(() => {
    setReply(null); setReplyText(""); setCopErr(null);
    api.grievance(id).then(setG).catch(() => setG(null));
    api.fcaw(id).then(setF).catch(() => setF(null));
  }, [id]);

  async function draftReply() {
    setCopErr(null);
    try {
      const r = await api.copilotReply(id);
      setReply(r);
      setReplyText(r.draft_text);
    } catch (e) {
      setCopErr(e instanceof ApiError ? e.message : "copilot failed (set Officer user ID)");
    }
  }

  if (!g) return null;
  return (
    <section className="rounded border bg-white p-3 text-sm">
      <div className="flex justify-between"><h2 className="font-semibold">{g.grievance_id}</h2><button onClick={onClose}>✕</button></div>
      <p className="my-2 whitespace-pre-wrap">{g.description}</p>
      <p>Status {g.status} · {g.department_id ?? "—"} · officer {g.officer_id ?? "unassigned"} · due {new Date(g.due_at).toLocaleString()}</p>
      <p>Priority {g.priority} ({g.priority_score.value?.toFixed(2) ?? "—"})<RecBadge text={g.priority_score.label} /></p>
      <FcawBars title="Priority" result={f?.priority} />
      <FcawBars title="Delay risk" result={f?.delay_risk} />
      <FcawBars title="Routing confidence" result={f?.routing_confidence} />
      <FcawBars title="Closure risk" result={f?.closure_risk} />
      <div className="mt-3 rounded border bg-slate-50 p-2">
        <div className="flex items-center justify-between">
          <span className="font-medium">Officer Copilot</span>
          <button type="button" onClick={() => void draftReply()} className="rounded bg-slate-800 px-2.5 py-1 text-xs text-white">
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
      <ol className="mt-2 list-decimal pl-5">{g.history.map((h, i) => <li key={i}>{h.from ?? "—"} → {h.to} ({h.actor}) {h.note}</li>)}</ol>
    </section>
  );
}
