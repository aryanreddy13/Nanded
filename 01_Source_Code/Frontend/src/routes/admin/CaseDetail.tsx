import { useEffect, useRef, useState } from "react";
import { ApiError, api, session, type AuditLogEntry, type CaseFcaw, type CopilotReply, type GrievanceDetail, type WhyCardData } from "../../api/client";
import { CasePath } from "../../components/CasePath";
import { Deadlines } from "../../components/Deadlines";
import { LangPicker } from "../../components/LangPicker";
import { Icon } from "../../components/Icon";
import { RecBadge } from "../../components/Badge";
import { FcawBars } from "../../components/FcawBars";
import { t, type Key } from "../../i18n";
import { WhyCard } from "../citizen/WhyCard";
import { CaseActions } from "./CaseActions";
import { CaseChecks } from "./CaseChecks";
import { AnonymousNote } from "./AnonymousNote";
import { CaseEscalation } from "./CaseEscalation";
import { CaseHandover } from "./CaseHandover";
import { CaseSame } from "./CaseSame";
import { People } from "../../components/SameProblem";
import { PolicyChanges } from "../../components/PolicyChanges";
import { DepartmentTasks } from "./DepartmentTasks";
import { ClosureReports } from "./ClosureReports";
import { VerificationPanel } from "./VerificationPanel";
import { CaseMessages, CasePhotos, Precedents, TraceLink } from "./CaseInsight";
import { Priority, statusName } from "./ui";

/** `news` goes up when somebody else, such as the citizen, added something: the case is read again under what is being typed. */
export function CaseDetail({ id, news = 0, onClose, onChanged }: { id: string; news?: number; onClose: () => void; onChanged?: () => void }) {
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [f, setF] = useState<CaseFcaw | null>(null);
  const [why, setWhy] = useState<WhyCardData | null>(null);
  const [logs, setLogs] = useState<AuditLogEntry[]>([]);
  const [reply, setReply] = useState<CopilotReply | null>(null);
  const [replyText, setReplyText] = useState("");
  const [copErr, setCopErr] = useState<string | null>(null);

  const [failed, setFailed] = useState(false);
  const [version, setVersion] = useState(0);  // reloads the case after an action

  useEffect(() => { setReply(null); setReplyText(""); setCopErr(null); }, [id]);

  useEffect(() => {
    setFailed(false);
    api.grievance(id, true).then(setG).catch(() => setFailed(true));  // what is on the screen stays
    api.fcaw(id).then(setF).catch(() => setF(null));
    api.why(id).then(setWhy).catch(() => setWhy(null));
    api.auditLogs(200).then((all) => setLogs(all.filter((e) => e.record.record_id === id))).catch(() => setLogs([]));
  }, [id, version, news]);

  const panel = useRef<HTMLElement | null>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const before = document.activeElement as HTMLElement | null;
    panel.current?.focus();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") close.current();
      if (e.key !== "Tab" || !panel.current) return;
      // keep the keyboard inside the case while it covers the page
      const stops = [...panel.current.querySelectorAll<HTMLElement>("button, input, select, textarea, summary, a[href]")].filter((el) => !el.hasAttribute("disabled"));
      const first = stops[0], last = stops[stops.length - 1];
      if (e.shiftKey && (document.activeElement === first || document.activeElement === panel.current)) { e.preventDefault(); last?.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first?.focus(); }
    };
    window.addEventListener("keydown", onKey);
    return () => { window.removeEventListener("keydown", onKey); before?.focus?.(); };
  }, []);

  async function draftReply() {
    setCopErr(null);
    try {
      const r = await api.copilotReply(id);
      setReply(r);
      setReplyText(r.draft_text);
    } catch (e) {
      setCopErr(e instanceof ApiError ? e.message : "The reply could not be drafted. Try again.");
    }
  }

  return (
    <div className="scrim fixed inset-0 z-40 flex justify-end bg-road-deep/55" role="dialog" aria-modal="true" aria-label={`Case ${id}`}
      onMouseDown={(e) => { if (e.target === e.currentTarget) onClose(); }}>
      <section ref={panel} tabIndex={-1} className="drawer h-full w-full max-w-2xl overflow-y-auto overscroll-contain bg-white outline-none">
        <header className="sticky top-0 z-10 flex items-center justify-between gap-2 page-top on-dark px-5 py-3 sm:gap-4 md:px-8">
          <h2 className="text-[1.25rem] leading-tight font-bold whitespace-nowrap sm:text-[1.5rem]">{id}</h2>
          <LangPicker />
          <button type="button" onClick={onClose} aria-label="Close drawer" className="btn size-11 min-h-0 p-0 hover:bg-road"><Icon name="close" size={26} /></button>
        </header>
        <div className="px-5 pt-6 pb-12 md:px-8">
        {failed && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{id} could not be loaded. Close it and try again.</p>}
        {!g && !failed && <div aria-hidden="true" className="space-y-4"><div className="skeleton h-20" /><div className="skeleton h-28" /><div className="skeleton h-40" /></div>}
        {g && (<>
        <People n={g.people} lang="en" />
        <p className="text-[1.25rem] leading-snug whitespace-pre-wrap">{g.description}</p>
        <CaseSame g={g} supervisor={(session.get()?.level ?? 0) >= 2} onChanged={() => { setVersion((v) => v + 1); onChanged?.(); }} />
        <CaseHandover key={`h-${g.grievance_id}`} g={g} onChanged={() => { setVersion((v) => v + 1); onChanged?.(); }} />
        {g.anonymous && <AnonymousNote id={g.grievance_id} asked={!!g.details_requested} onShown={() => setVersion((v) => v + 1)} />}
        <CasePhotos key={`${g.details_requested}-${news}`} id={g.grievance_id} />
        <ClosureReports id={g.grievance_id} version={version} />
        <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 sm:grid-cols-3">
          {([
            ["Status", <span key="s">{statusName(g.status)}{g.handover?.waiting && <span className="block font-normal text-soft">Not accepted yet</span>}</span>],
            [g.deadlines?.rework.length ? "Original deadline" : "Due", new Date(g.due_at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" })],
            ["Priority", <span key="p"><Priority level={g.priority ?? ""} score={g.priority_score?.value?.toFixed(2)} /><RecBadge text={g.priority_score?.label ?? "recommendation"} /></span>],
            ["Department", g.department_name?.en ?? g.department_id ?? "Not set"],
            ["Taluka", g.taluka ?? "Not set"],
            ["Policy", `V${g.policy_version ?? 1}`],
          ] as const).map(([k, v]) => <div key={k}><dt className="text-xs text-soft">{k}</dt><dd className="font-medium">{v}</dd></div>)}
        </dl>
        {!!g.deadlines?.rework.length && <Deadlines data={g.deadlines} lang="en" />}
        {!!g.policy_changes?.length && <PolicyChanges changes={g.policy_changes} lang="en" />}
        {(!!g.answers?.length || !!g.questions?.length) && (
          <section className="mt-6 rounded-2xl bg-ground p-5">
            <h3 className="mb-2 text-base font-bold">What the policy asks</h3>
            <dl className="space-y-2">
              {g.answers?.map((a) => <div key={a.field}><dt className="text-xs text-soft">{a.question}</dt><dd className="font-medium">{a.answer}{!a.current && <span className="font-normal text-soft"> (given under an earlier policy)</span>}</dd></div>)}
              {g.questions?.map((q) => <div key={q.id}><dt className="text-xs text-soft">{q.prompt.en}</dt><dd>Waiting for the citizen</dd></div>)}
            </dl>
          </section>
        )}
        {(!!g.processing?.length || !!g.first_response) && <CaseChecks id={g.grievance_id} checks={g.processing ?? []} first={g.first_response} supervisor={(session.get()?.level ?? 0) >= 2} onChanged={() => setVersion((v) => v + 1)} />}
        {!!g.asked_by_department?.length && (
          <section className="mt-6 rounded-2xl bg-ground p-5">
            <h3 className="mb-2 text-base font-bold">Asked the citizen</h3>
            <dl className="space-y-2">{g.asked_by_department.map((q) => <div key={q.id}><dt className="text-soft">{q.question}</dt><dd className="font-medium">{q.answered ? q.answer ?? "Answered" : "Waiting for the citizen"}</dd></div>)}</dl>
          </section>
        )}
        <div className="mt-8"><CasePath status={g.status} lang="en" /></div>

        {(session.get()?.level ?? 0) >= 2 && <CaseEscalation id={g.grievance_id} version={version} supervisor closed={g.status === "CLOSED"} onChanged={() => { setVersion((v) => v + 1); onChanged?.(); }} />}
        <DepartmentTasks id={g.grievance_id} version={version} supervisor={(session.get()?.level ?? 0) >= 2} onChanged={() => { setVersion((v) => v + 1); onChanged?.(); }} />

        <CaseActions key={g.grievance_id} g={g} onChanged={() => { setVersion((v) => v + 1); onChanged?.(); }} />

        {f && (f.priority || f.delay_risk || f.routing_confidence || f.closure_risk) && (
          <section className="mt-8">
            <h3 className="mb-2 text-base font-bold">How the scores were reached</h3>
            <FcawBars title="Priority" result={f.priority} />
            <FcawBars title="Delay risk" result={f.delay_risk} />
            <FcawBars title="Routing confidence" result={f.routing_confidence} />
            <FcawBars title="Closure risk" result={f.closure_risk} />
          </section>
        )}

        {why && <div className="mt-3"><WhyCard data={{ ...why, top_precedents: [] }} /></div>}
        <Precedents id={id} />

        <section className="border-t border-line py-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-base font-bold">Reply to the citizen</h3>
            <button type="button" onClick={() => void draftReply()} className="btn btn-quiet btn-sm">Draft reply in citizen's language</button>
          </div>
          {reply && (
            <label className="mt-3 block">
              <span className="text-soft">Language: {reply.language}. Nothing is sent until you send it.<RecBadge text={reply.label} /></span>
              <textarea className="field mt-1.5" rows={4} value={replyText} onChange={(e) => setReplyText(e.target.value)} />
            </label>
          )}
          {copErr && <p role="alert" className="mt-2 font-medium text-red-600">{copErr}</p>}
        </section>

        {g.history.length > 0 && (
          <section className="border-t border-line py-5">
            <h3 className="text-base font-bold">History</h3>
            <ol className="mt-3 space-y-2.5">
              {g.history.map((h, i) => (
                <li key={i} className="grid grid-cols-[8.5rem_1fr] gap-4">
                  <span className="text-xs text-soft">{new Date(h.at).toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}</span>
                  <span><strong className="font-semibold">{statusName(h.to)}</strong> <span className="text-soft">{[t("en", `actor_${h.by_supervisor ? "SUPERVISOR" : h.actor}` as Key) ?? h.actor, h.note].filter(Boolean).join(": ")}</span></span>
                </li>
              ))}
            </ol>
          </section>
        )}

        <CaseMessages id={id} version={version} />
        <VerificationPanel id={id} version={version} onChanged={onChanged} />

        {logs.length > 0 && (
          <details className="border-t border-line py-5">
            <summary className="cursor-pointer text-base font-bold">Audit ledger ({logs.length} entries)</summary>
            <ul className="mt-3 space-y-2 text-xs">
              {logs.map((e) => (
                <li key={e.seq} className="grid grid-cols-[3.5rem_1fr] gap-3">
                  <span className="text-soft">#{e.seq}</span>
                  <span><strong className="font-semibold">{t("en", `actor_${e.record.actor}` as Key) ?? e.record.actor}</strong> {[e.record.tool, e.record.decision, e.record.policy_rule].filter(Boolean).join(", ")}</span>
                </li>
              ))}
            </ul>
          </details>
        )}
        <TraceLink id={id} />
        </>)}
        </div>
      </section>
    </div>
  );
}
