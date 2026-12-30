import { useState } from "react";
import { ApiError, api, citizen, type Answers, type GrievanceDetail, type UrgentReason } from "../../api/client";
import { CasePath } from "../../components/CasePath";
import { DepartmentProgress } from "../../components/DepartmentProgress";
import { Deadlines, indianDay } from "../../components/Deadlines";
import { PolicyChanges } from "../../components/PolicyChanges";
import { StageCard } from "../../components/StageCard";
import { Icon } from "../../components/Icon";
import { CallNow, People, UrgentReasons } from "../../components/SameProblem";
import { AskedByDepartment } from "../../components/AskedByDepartment";
import { QuestionForm } from "../../components/QuestionForm";
import { LangPicker } from "../../components/LangPicker";
import { Resolution } from "./Resolution";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";

const ERRORS: Record<number, Key> = { 429: "remindSoon", 403: "errProof", 404: "errNotFound", 409: "errState" };

const CODE_ERRORS: Record<number, Key> = { 401: "loginBadCode", 410: "loginExpired", 422: "errPhone", 429: "loginTooMany", 503: "loginLater" };

export function Track() {
  const [lang, setLang] = useLang();
  const [id, setId] = useState("");
  const [phone, setPhone] = useState("");
  const [caseCode, setCaseCode] = useState("");
  const [reason, setReason] = useState("");
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [msg, setMsg] = useState<{ key: Key; status: string } | null>(null);
  const [error, setError] = useState<Key | null>(null);
  const [otp, setOtp] = useState<string | null>(null); // null until a code was sent
  const [verified, setVerified] = useState<string | null>(null);  // the pass a right code gave; "" where no code can be sent
  const [busy, setBusy] = useState(false);
  const [follows, setFollows] = useState(false);  // the server said that somebody else reported it first
  const [more, setMore] = useState("");
  const [asksWhy, setAsksWhy] = useState(false);
  const [said, setSaid] = useState<{ text: string; call?: boolean } | null>(null);

  const byCode = Boolean(g && (g.needs_code ?? g.sensitive)); // no phone number is stored with this case
  const status = (s: string) => t(lang, `st_${s}` as Key) ?? s;
  const notFirst = (e: unknown) => e instanceof ApiError && (e.detail as { code?: string } | null)?.code === "first_citizen_only";
  const fail = (e: unknown) => notFirst(e) ? setFollows(true) : setError(e instanceof ApiError ? (e.status === 403 && byCode ? "codeWrong" : ERRORS[e.status]) ?? "errGeneric" : "errNetwork");

  async function go(which = id.trim()) {
    setError(null); setMsg(null); setG(null); setOtp(null); setVerified(null); setSaid(null); setFollows(false); setAsksWhy(false);
    try {
      setG(await api.grievance(which));
    } catch (e) { fail(e); }
  }

  const me = citizen.get(); // a login already proves whose case it is
  // Shield Mode cases store no phone number: the private case code is the only proof of who the citizen is.
  /** A confidential case can only be answered with its code; say so before asking the server. */
  function codeMissing(): boolean {
    if (!byCode || caseCode.trim()) return false;
    setMsg(null); setError("codeNeeded");
    return true;
  }
  const proof = () => (byCode ? { case_token: caseCode.trim() || undefined } : me ? {} : { phone: phone.trim() || undefined });

  /** Closing is final, so the citizen's phone has to agree: a number for the code, and the case code of a confidential case. */
  const closing = () => ({ phone: me?.phone || phone.trim() || undefined, ...(byCode ? { case_token: caseCode.trim() } : {}) });
  const failClosing = (e: unknown) => {
    const s = e instanceof ApiError ? e.status : 0;
    const twilio = e instanceof ApiError && (e.detail as { twilio_code?: number } | null)?.twilio_code;
    if (notFirst(e)) setFollows(true);
    else if (s === 403 && twilio) setError("loginTrial");
    else if (CODE_ERRORS[s]) setError(CODE_ERRORS[s]);
    else fail(e);
  };

  /** First step: the code. Where the server cannot send one, the citizen goes on without. */
  async function sendCode() {
    if (!g || codeMissing()) return;
    setError(null); setMsg(null); setBusy(true);
    try {
      if ((await api.confirmCode(g.grievance_id, closing())).needed) setOtp("");
      else setVerified("");
    } catch (e) { failClosing(e); } finally { setBusy(false); }
  }

  async function verify() {
    if (!g) return;
    setError(null); setBusy(true);
    try { setVerified((await api.confirmVerify(g.grievance_id, { ...closing(), otp: (otp ?? "").trim() })).verified); setOtp(null); } catch (e) { failClosing(e); } finally { setBusy(false); }
  }

  /** Second step, only for a verified citizen: approve the work or disapprove it. */
  async function decide(yes: boolean) {
    if (!g) return;
    setError(null); setMsg(null);
    if (!yes && reason.trim().length < 3) { setError("reasonNeeded"); return; }
    setBusy(true);
    try {
      const sure = { ...proof(), ...(verified ? { verified } : {}) };
      const r = yes ? await api.confirmResolution(g.grievance_id, sure) : await api.disputeResolution(g.grievance_id, { ...sure, reason: reason.trim() });
      await go();
      setMsg({ key: yes ? "confirmed" : "disputed", status: r.status });
    } catch (e) {
      if (e instanceof ApiError && e.status === 428) { setVerified(null); setError("verifyAgain"); } else fail(e);
    } finally { setBusy(false); }
  }

  async function remind() {
    if (!g || codeMissing()) return;
    setError(null); setMsg(null);
    try {
      await api.remind(g.grievance_id, proof());
      setMsg({ key: "remindSent", status: g.status });
    } catch (e) { fail(e); }
  }

  async function answer(answers: Answers) {
    if (!g || codeMissing()) return;
    setError(null); setMsg(null); setBusy(true);
    try {
      await api.answer(g.grievance_id, { ...proof(), answers });
      await go();
      setMsg({ key: "answersSaved", status: g.status });
    } catch (e) { if (e instanceof ApiError && e.status === 422) setError("errAnswers"); else fail(e); } finally { setBusy(false); }
  }

  async function answerDepartment(question: number, text: string) {
    if (!g || codeMissing()) return;
    setError(null); setMsg(null); setBusy(true);
    try {
      await api.answerDepartment(g.grievance_id, question, { ...proof(), answer: text });
      await go();
      setMsg({ key: "answerSent", status: g.status });
    } catch (e) { fail(e); } finally { setBusy(false); }
  }

  /** More words for the same case, or that it became urgent: never a second case. */
  async function add(reason?: UrgentReason) {
    if (!g || codeMissing()) return;
    setError(null); setMsg(null); setSaid(null); setBusy(true);
    try {
      const r = await api.addUpdate(g.grievance_id, { ...proof(), kind: reason ? "urgent" : "details", ...(reason ? { reason } : {}), text: more.trim(), language: lang });
      setMore(""); setAsksWhy(false);
      setSaid({ text: t(lang, !reason ? "smAdded" : r.urgent ? "smUrgentSent" : "smUrgentOnce"), call: r.emergency });
    } catch (e) { fail(e); } finally { setBusy(false); }
  }

  async function still() {
    if (!g) return;
    setError(null); setSaid(null); setBusy(true);
    try {
      const r = await api.still(g.grievance_id, { ...(me ? {} : { phone: phone.trim() || undefined }), language: lang });
      setSaid({ text: t(lang, "smStillDone").replace("{id}", r.grievance_id), call: Boolean(r.banner) });
    } catch (e) { fail(e); } finally { setBusy(false); }
  }
  const follower = follows || g?.my_role === "follower";
  const h = g?.handover, openQuestion = !!g?.questions?.length || !!g?.asked_by_department?.some((q) => !q.answered);

  return (
    <main lang={lang} className="pb-28 md:pb-16">
      <div className="page-top on-dark">
        <form className="mx-auto max-w-6xl px-5 pt-6 pb-10 md:px-8 md:pt-10 md:pb-14" onSubmit={(e) => { e.preventDefault(); if (id.trim()) void go(); }}>
          <LangPicker lang={lang} onPick={setLang} />
          <h1 className="display mt-8 text-[clamp(2.5rem,6vw,4.5rem)]">{t(lang, "track")}</h1>
          <div className="mt-6 flex max-w-xl flex-col gap-3 sm:flex-row">
            <input className="field min-h-14 border-0 text-[1.25rem] font-semibold" aria-label={t(lang, "trackId")} aria-describedby="track-hint" autoCapitalize="characters" value={id} onChange={(e) => setId(e.target.value)} placeholder="NS-000001" />
            <button type="submit" className="btn btn-quiet min-h-14 px-8 text-[1.125rem]" disabled={!id.trim()}>{t(lang, "trackBtn")}</button>
          </div>
          <p id="track-hint" className="mt-3">{t(lang, "trackHint")}</p>
        </form>
      </div>
      <div className="mx-auto max-w-6xl px-5 md:px-8">
      {error && <p role="alert" className="mt-6 max-w-xl rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{t(lang, error)}</p>}
      {g && (
        <div className="arrive pt-10">
          <People n={g.people} lang={lang} />
          <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-1">
            <strong className="display text-[2.5rem]">{g.grievance_id}</strong>
            <span className="text-base font-semibold">
              {status(g.status)}{!g.deadlines?.rework.length && `, ${t(lang, "due")} ${indianDay(g.due_at, lang)}`}
            </span>
          </div>
          <p className="mt-1 text-soft">
            {g.department_name && `${t(lang, "withDepartment")}: ${g.department_name[lang]}. `}
            {t(lang, "submittedOn")}: {indianDay(g.submitted_at, lang)}
            {g.first_response && !g.first_response.responded_at && `. ${t(lang, g.first_response.status === "missed" ? "answerLate" : "answerBy")}: ${indianDay(g.first_response.due_at, lang)}`}
          </p>
          {g.area_incident && <p className="mt-2 w-fit rounded-lg bg-marigold-tint px-3 py-1.5 font-semibold">{g.area_incident.title}</p>}
          {g.main_case && (
            <p className="mt-2 font-medium">{t(lang, "smMain")} <button type="button" className="link" onClick={() => { setId(g.main_case!.grievance_id); void go(g.main_case!.grievance_id); }}>{g.main_case.grievance_id}</button>: {status(g.main_case.status)}.{g.main_case.closed_with && ` ${t(lang, "smClosedWith")}`}</p>
          )}
          {h && !["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status) && (h.supervisor_decides || g.status === "HUMAN_REVIEW" ? <p className="mt-2 font-medium">{t(lang, "hoSupervisor")}</p>
            : g.department_name && (h.waiting || h.accepted_at) && <p className="mt-2 font-medium">{t(lang, h.waiting ? "hoSent" : "hoAccepted").replace("{d}", g.department_name[lang])}{!h.waiting && h.accepted_at && `, ${indianDay(h.accepted_at, lang)}`}</p>)}
          {g.stage && (g.stage.reopened > 0 || g.stage.level !== "department") && g.status !== "CLOSED" && <StageCard stage={g.stage} lang={lang} />}
          {!!g.deadlines?.rework.length && <Deadlines data={g.deadlines} lang={lang} />}
          {!!g.policy_changes?.length && <PolicyChanges changes={g.policy_changes} lang={lang} />}
          <div className="mt-8"><CasePath key={g.grievance_id + g.status} status={g.status} lang={lang} car /></div>
          {!!g.departments?.length && <DepartmentProgress items={g.departments} lang={lang} />}
          {msg && <p role="status" className="mt-8 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{t(lang, msg.key)}: {status(msg.status)}</p>}

          {!!g.questions?.length && (
            <section className="sheet mt-10 max-w-2xl p-5 md:p-7">
              <QuestionForm key={g.questions.map((q) => q.id).join()} questions={g.questions} lang={lang} busy={busy} onSave={(a) => void answer(a)}>
                {byCode ? (
                  <label className="block font-medium">{t(lang, "caseCode")}
                    <input className="field mt-1" autoComplete="off" value={caseCode} onChange={(e) => setCaseCode(e.target.value)} />
                  </label>
                ) : !me && (
                  <label className="block font-medium">{t(lang, "trackPhone")}
                    <input className="field mt-1" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
                  </label>
                )}
              </QuestionForm>
            </section>
          )}

          {!!g.asked_by_department?.length && (
            <AskedByDepartment items={g.asked_by_department} lang={lang} busy={busy} onSend={(q, a) => void answerDepartment(q, a)}>
              {byCode ? (
                <label className="block font-medium">{t(lang, "caseCode")}
                  <input className="field mt-1" autoComplete="off" value={caseCode} onChange={(e) => setCaseCode(e.target.value)} />
                </label>
              ) : !me && (
                <label className="block font-medium">{t(lang, "trackPhone")}
                  <input className="field mt-1" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
                </label>
              )}
            </AskedByDepartment>
          )}

          {(g.status === "PROVISIONALLY_CLOSED" || g.history.some((h) => h.to === "PROVISIONALLY_CLOSED")) && (
            <Resolution key={g.grievance_id + g.status} id={g.grievance_id} lang={lang} mine={Boolean(me) && !byCode} proof={proof} blocked={codeMissing} onError={fail} />
          )}
          {said && <div className="mt-8 space-y-4">{said.call && <CallNow lang={lang} />}<p role="status" className="rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{said.text}</p></div>}
          {follower && ["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status) && (
            <section className="sheet mt-10 p-5 md:p-7">
              {g.status === "PROVISIONALLY_CLOSED" && <h2 className="text-[1.5rem] leading-tight font-bold">{t(lang, "smWait")}</h2>}
              <p className="mt-2 max-w-[60ch] text-soft">{t(lang, "smWaitNote")}</p>
              <button type="button" disabled={busy} onClick={() => void still()} className="btn btn-danger mt-5">{t(lang, "smStill")}</button>
            </section>
          )}
          {!follower && (g.status === "PROVISIONALLY_CLOSED" || g.main_case?.closed_with) && (
            <section className="sheet mt-10 p-5 md:p-7">
              <h2 className="text-[1.5rem] leading-tight font-bold">{t(lang, "isFixed")}</h2>
              {verified === null ? (<>
                <p className="mt-2 max-w-[60ch] text-soft">{t(lang, "verifyFirst")}</p>
                <div className="mt-4 grid gap-4 md:grid-cols-2">
                  {byCode && (
                    <label className="font-medium">{t(lang, "caseCode")}
                      <input className="field mt-1" autoComplete="off" value={caseCode} onChange={(e) => setCaseCode(e.target.value)} />
                    </label>
                  )}
                  {!me?.phone && (
                    <label className="font-medium">{t(lang, byCode ? "loginPhone" : "trackPhone")}
                      <input className="field mt-1" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
                    </label>
                  )}
                </div>
                {otp !== null && (
                  <form className="mt-5 flex max-w-xl flex-wrap items-end gap-3" onSubmit={(e) => { e.preventDefault(); void verify(); }}>
                    <label className="font-medium">{t(lang, "closeCode")}
                      <input autoFocus className="field mt-1 text-[1.25rem] font-semibold tracking-[0.2em]" inputMode="numeric" autoComplete="one-time-code" maxLength={10} value={otp} onChange={(e) => setOtp(e.target.value.replace(/\D/g, ""))} />
                    </label>
                    <button type="submit" disabled={busy || otp.length < 4} className="btn btn-primary">{t(lang, "verifyDo")}</button>
                  </form>
                )}
                <button type="button" disabled={busy} onClick={() => void sendCode()} className={`btn mt-5 ${otp === null ? "btn-primary" : "btn-quiet"}`}>{t(lang, otp === null ? "verifySend" : "loginAgain")}</button>
              </>) : (<>
                {verified && <p role="status" className="mt-3 max-w-xl rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{t(lang, "verifyOk")}</p>}
                <label className="mt-4 block max-w-xl font-medium">{t(lang, "disputeReason")}
                  <input className="field mt-1" value={reason} onChange={(e) => setReason(e.target.value)} />
                </label>
                <div className="mt-5 flex flex-wrap gap-3">
                  <button type="button" disabled={busy} onClick={() => void decide(true)} className="btn btn-primary">{t(lang, "confirmFix")}</button>
                  <button type="button" disabled={busy} onClick={() => void decide(false)} className="btn btn-danger">{t(lang, "disputeFix")}</button>
                </div>
              </>)}
            </section>
          )}

          {!["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status) && (
            <section className="mt-10 flex max-w-2xl flex-wrap items-end gap-4">
              {byCode && !openQuestion && (
                <label className="font-medium">{t(lang, "caseCode")}
                  <input className="field mt-1" autoComplete="off" value={caseCode} onChange={(e) => setCaseCode(e.target.value)} />
                </label>
              )}
              {!byCode && !me && !openQuestion && (
                <label className="font-medium">{t(lang, "trackPhone")}
                  <input className="field mt-1" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
                </label>
              )}
              <button type="button" onClick={() => void remind()} className="btn btn-act"><Icon name="bell" />{t(lang, "homeRemind")}</button>
            </section>
          )}

          {!["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status) && (
            <section className="sheet mt-8 max-w-2xl p-5 md:p-7">
              <h2 className="text-base font-bold">{t(lang, "smAddTitle")}</h2>
              <label className="mt-3 block font-medium">{t(lang, "smAddText")}
                <textarea className="field mt-1" rows={2} maxLength={2000} value={more} onChange={(e) => setMore(e.target.value)} />
              </label>
              <div className="mt-4 flex flex-wrap gap-3">
                <button type="button" disabled={busy || !more.trim()} onClick={() => void add()} className="btn btn-primary">{t(lang, "smAddSend")}</button>
                <button type="button" disabled={busy} aria-expanded={asksWhy} onClick={() => setAsksWhy(!asksWhy)} className="btn btn-quiet"><Icon name="alert" />{t(lang, "smUrgent")}</button>
              </div>
              {asksWhy && <UrgentReasons lang={lang} busy={busy} onPick={(r) => void add(r)} />}
            </section>
          )}

          <div className="mt-12 max-w-2xl">
            {g.history.length > 0 && (
              <section className="border-t border-line py-5">
                <h2 className="text-base font-bold">{t(lang, "history")}</h2>
                <ol className="mt-3 space-y-3">
                  {g.history.map((h, i) => (
                    <li key={i}>
                      <span className="font-semibold">{status(h.to)}</span>
                      {/* Automatic steps show only their result here; officers see how they were decided. */}
                      {h.actor !== "AI_SYSTEM" && <span className="text-soft"> ({t(lang, `actor_${h.by_supervisor ? "SUPERVISOR" : h.actor}` as Key) ?? h.actor})</span>}
                      {/* notes are written in English by the system or an officer */}
                      {lang === "en" && h.actor !== "AI_SYSTEM" && h.note && <div className="text-soft">{h.note}</div>}
                    </li>
                  ))}
                </ol>
              </section>
            )}
          </div>
        </div>
      )}
      </div>
    </main>
  );
}
