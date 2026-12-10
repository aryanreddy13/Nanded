import { useEffect, useState } from "react";
import {
  ApiError, api, userId,
  type AuditLogEntry, type CaseFcaw, type ClosureReportResult, type CopilotReply, type GrievanceDetail, type WhyCardData,
} from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { FcawBars } from "../../components/FcawBars";
import { WhyCard } from "../citizen/WhyCard";

export function CaseDetail({ id, onClose, demoMode = false, refreshKey = 0 }: { id: string; onClose: () => void; demoMode?: boolean; refreshKey?: number }) {
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [f, setF] = useState<CaseFcaw | null>(null);
  const [why, setWhy] = useState<WhyCardData | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [reply, setReply] = useState<CopilotReply | null>(null);
  const [replyText, setReplyText] = useState("");
  const [copErr, setCopErr] = useState<string | null>(null);
  const [aiSuggestMsg, setAiSuggestMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [closureNote, setClosureNote] = useState("");
  const [closureFile, setClosureFile] = useState<File | null>(null);
  const [closureRes, setClosureRes] = useState<ClosureReportResult | null>(null);
  const [closureErr, setClosureErr] = useState<string | null>(null);
  const [submittingClosure, setSubmittingClosure] = useState(false);

  const loadAll = () => {
    api.grievance(id).then(setG).catch(() => setG(null));
    api.fcaw(id).then(setF).catch(() => setF(null));
    api.why(id).then(setWhy).catch(() => setWhy(null));
    api.auditLogs(200).then((all) => setLogs(all.filter((e) => e.record.record_id === id))).catch(() => setLogs([]));
  };

  useEffect(() => {
    setReply(null); setReplyText(""); setCopErr(null); setAiSuggestMsg(null);
    setClosureNote(""); setClosureFile(null); setClosureRes(null); setClosureErr(null);
    loadAll();
  }, [id, refreshKey]);

  async function submitClosure() {
    if (!g) return;
    setClosureErr(null); setClosureRes(null);
    const active = userId.get() || g.officer_id || "";
    if (!active) { setClosureErr("Select Login as (demo login) officer first."); return; }
    if (closureNote.trim().length < 5) { setClosureErr("Enter repair details (at least 5 characters)."); return; }
    setSubmittingClosure(true);
    try {
      const r = await api.submitClosureReport(g.grievance_id, {
        officer_id: active,
        action_text: closureNote.trim(),
        file: closureFile,
      });
      setClosureRes(r);
      loadAll();
    } catch (e) {
      setClosureErr(e instanceof ApiError ? e.message : "closure report failed");
    } finally {
      setSubmittingClosure(false);
    }
  }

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

        {(g.delay || (g.checkpoints && g.checkpoints.length > 0)) && (
          <div className="mt-3 rounded-lg border border-indigo-200 bg-indigo-50/60 p-3 text-xs">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex flex-wrap items-center gap-3">
                <span>
                  <strong className="text-indigo-950">ETA range:</strong>{" "}
                  {g.delay?.eta_low ?? why?.eta_range[0] ?? "—"} to {g.delay?.eta_high ?? why?.eta_range[1] ?? "—"}
                </span>
                <span>
                  <strong className="text-indigo-950">P(miss):</strong>{" "}
                  {g.delay?.p_miss != null ? `${Math.round(g.delay.p_miss * 100)}%` : "—"}
                </span>
              </div>
              <RecBadge text={g.delay?.label ?? "recommendation"} />
            </div>
            {g.checkpoints && g.checkpoints.length > 0 && (
              <div className="mt-2">
                <div className="mb-1 flex items-center justify-between text-[11px] font-semibold text-indigo-950">
                  <span>Watchdog checkpoints (50% / 75% / pre-breach)</span>
                  <span className="font-normal text-slate-600">Reminders sent: {g.reminders_sent ?? 0}</span>
                </div>
                <div className="grid grid-cols-3 gap-1.5">
                  {g.checkpoints.map((cp) => (
                    <div
                      key={cp.kind}
                      className={`rounded border p-1.5 ${
                        cp.fired_at ? "border-emerald-300 bg-emerald-50 text-emerald-950" : "border-stone-200 bg-white text-slate-700"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-1 font-semibold">
                        <span>{cp.label}</span>
                        <span className={`rounded px-1 text-[10px] ${cp.fired_at ? "bg-emerald-200 text-emerald-900" : "bg-stone-100 text-slate-600"}`}>
                          {cp.fired_at ? "Fired" : "Next"}
                        </span>
                      </div>
                      <div className="mt-0.5 text-[10px] text-slate-500">
                        {new Date(cp.fired_at ?? cp.due_at).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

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
          {!closureRes && <FcawBars title="Closure risk" result={f?.closure_risk} />}
        </div>

        {why && <WhyCard data={why} />}

        {(g.status === "ASSIGNED" || g.status === "IN_PROGRESS" || g.status === "REOPENED") && (
          <div className="mt-3 rounded-lg border border-stone-200 bg-stone-50 p-3 text-xs">
            <div className="flex items-center justify-between">
              <span className="font-semibold text-indigo-950">Submit closure report & evidence</span>
              {g.officer_id && <span className="text-[11px] text-slate-500">Assigned: {g.officer_id}</span>}
            </div>
            <textarea
              aria-label="Closure action note"
              rows={2}
              className="mt-2 w-full rounded border border-stone-300 bg-white p-2 text-xs"
              placeholder="Describe field work completed (min 5 chars)..."
              value={closureNote}
              onChange={(e) => setClosureNote(e.target.value)}
            />
            <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
              <input
                aria-label="Evidence photo"
                type="file"
                accept="image/*"
                className="text-[11px] text-slate-700"
                onChange={(e) => setClosureFile(e.target.files?.[0] ?? null)}
              />
              <button
                type="button"
                disabled={submittingClosure}
                onClick={() => void submitClosure()}
                className="rounded-lg bg-emerald-700 px-3 py-1 font-semibold text-white hover:bg-emerald-800 disabled:bg-slate-400"
              >
                {submittingClosure ? "Verifying..." : "Submit closure report"}
              </button>
            </div>
            {closureErr && <p className="mt-1.5 font-medium text-red-700">{closureErr}</p>}
          </div>
        )}

        {closureRes && (
          <div className="mt-3 space-y-2 rounded-lg border border-emerald-300 bg-emerald-50/70 p-3 text-xs">
            <div className="flex flex-wrap items-center gap-2 font-semibold text-indigo-950">
              <span>Outcome: {closureRes.status}</span>
              {closureRes.location_source && (
                <span className="rounded bg-sky-100 px-1.5 py-0.5 text-[10px] text-sky-900">
                  GPS: {closureRes.location_source.toUpperCase()}
                </span>
              )}
              <span className="rounded bg-white px-1.5 py-0.5 text-[10px] text-slate-700">{closureRes.rule_id}</span>
            </div>
            <FcawBars title="Closure risk" result={{ ...closureRes.closure_risk, function: "closure_risk" }} />
          </div>
        )}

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
          {[
            ...g.history.map((h) => ({
              at: h.at,
              tag: h.to,
              tone: "bg-indigo-100 text-indigo-900",
              text: `${h.from ?? "—"} → ${h.to} (${h.actor}) ${h.note}`,
            })),
            ...(g.notifications ?? []).map((n) => ({
              at: n.at,
              tag: `${n.channel.toUpperCase()} (${n.template})`,
              tone: n.template === "escalation" ? "bg-red-100 text-red-900" : "bg-amber-100 text-amber-900",
              text: `[mock ${n.channel}] → ${n.recipient_ref}: ${n.body}`,
            })),
            ...(g.alerts ?? []).map((a) => ({
              at: a.at,
              tag: `ALERT:${a.kind.toUpperCase()}`,
              tone: a.kind === "escalation" ? "bg-red-600 text-white" : "bg-orange-100 text-orange-900",
              text: `[${a.tier}] ${a.message}${a.acknowledged_by ? ` (ack by ${a.acknowledged_by})` : ""}`,
            })),
            ...logs
              .filter((e) => e.record.tool === "watchdog" && e.record.decision === "REASSIGN_SUGGESTED")
              .map((e) => ({
                at: e.created_at,
                tag: "WORKLOAD CHECK",
                tone: "bg-sky-100 text-sky-900",
                text: e.record.reasoning_summary ?? "75% checkpoint workload check",
              })),
          ]
            .sort((a, b) => new Date(a.at).getTime() - new Date(b.at).getTime())
            .map((ev, i) => (
              <li key={i} className="flex flex-wrap items-baseline gap-1.5">
                <span className={`rounded px-1.5 py-0.5 text-[10px] font-semibold ${ev.tone}`}>{ev.tag}</span>
                <span className="text-slate-800">{ev.text}</span>
              </li>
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
