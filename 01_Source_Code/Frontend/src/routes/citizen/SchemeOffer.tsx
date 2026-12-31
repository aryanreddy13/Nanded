import { useEffect, useRef, useState } from "react";
import { api, type Answers, type Lang, type Scheme, type SchemeAnswer } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { QuestionForm } from "../../components/QuestionForm";
import { t } from "../../i18n";

const TONE = { likely: "bg-road-tint text-road-deep", check: "bg-marigold-tint", unlikely: "bg-red-tint text-[#8f1c13]" };

/** After a complaint: a government scheme that may fit, its questions, and what the answers mean. `onOpen` hides the receipt meanwhile. */
export function SchemeOffer({ sessionId, draftId, grievanceId, lang, onOpen }: {
  sessionId: string; draftId: string; grievanceId: string; lang: Lang; onOpen: (open: boolean) => void;
}) {
  const [scheme, setScheme] = useState<Scheme | null>(null);
  const [step, setStep] = useState<"offer" | "ask">("offer");
  const [answer, setAnswer] = useState<SchemeAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const head = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let gone = false;
    // The complaint is already safe: without an answer there is simply nothing to suggest.
    api.scheme({ session_id: sessionId, draft_id: draftId }).then((r) => { if (!gone) setScheme(r.scheme); }).catch(() => {});
    return () => { gone = true; };
  }, [sessionId, draftId]);
  useEffect(() => { if (step === "ask") { head.current?.focus({ preventScroll: true }); window.scrollTo?.({ top: 0 }); } }, [step, answer]);

  if (!scheme) return null;
  const id = scheme.id;

  function more() { setStep("ask"); onOpen(true); }
  function leave() { setScheme(null); onOpen(false); }
  async function check(answers: Answers) {
    setBusy(true); setFailed(false);
    try { setAnswer(await api.schemeCheck({ session_id: sessionId, draft_id: draftId, scheme_id: id, answers })); } catch { setFailed(true); } finally { setBusy(false); }
  }

  const about = (
    <>
      <p className="text-soft">{t(lang, "scOffer")} <RecBadge text={t(lang, "recommendation")} /></p>
      <h2 ref={head} tabIndex={-1} className="mt-1 text-[1.5rem] leading-tight font-bold outline-none">{scheme.name[lang]}</h2>
      <p className="mt-2 max-w-[58ch]">{scheme.benefit[lang]}</p>
    </>
  );
  if (step === "offer") {
    return (
      <section className="sheet rise mt-8 p-5 md:p-7">
        {about}
        <div className="mt-5 flex flex-wrap gap-3">
          <button type="button" className="btn btn-primary" onClick={more}>{t(lang, "scMore")}</button>
          <button type="button" className="btn btn-quiet" onClick={leave}>{t(lang, "scNo")}</button>
        </div>
      </section>
    );
  }
  return (
    <section className="sheet p-5 md:p-7">
      <p className="mb-4 font-semibold">{t(lang, "submitted")}: {grievanceId}</p>
      {about}
      <div className="mt-6 border-t border-line pt-6">
        {!answer ? (
          <>
            <QuestionForm questions={scheme.questions} lang={lang} busy={busy} onSave={(a) => void check(a)} title={t(lang, "scQuestions")} note={t(lang, "scQuestionsNote")} save={t(lang, "scCheck")}>
              {failed && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{t(lang, "errNetwork")}</p>}
            </QuestionForm>
            <button type="button" className="btn btn-quiet mt-3" onClick={leave}>{t(lang, "scNo")}</button>
          </>
        ) : (
          <div className="space-y-5">
            <div role="status" className={`rounded-xl p-4 ${TONE[answer.result]}`}>
              <p className="text-[1.25rem] leading-tight font-bold">{t(lang, `sc_${answer.result}`)}</p>
              {answer.reasons.map((r) => <p key={r.en} className="mt-2">{r[lang]}</p>)}
            </div>
            <p className="max-w-[58ch] text-soft">{t(lang, "scDecides")}</p>
            {answer.result !== "unlikely" && (
              <>
                <div><h3 className="font-bold">{t(lang, "scApply")}</h3><p className="mt-1 max-w-[58ch]">{answer.apply[lang]}</p></div>
                {answer.tips.map((r) => <p key={r.en} className="max-w-[58ch]">{r[lang]}</p>)}
                <div><h3 className="font-bold">{t(lang, "scDocuments")}</h3><ul className="mt-1 list-disc pl-5">{answer.documents.map((d) => <li key={d.en}>{d[lang]}</li>)}</ul></div>
              </>
            )}
            <p className="flex flex-wrap gap-x-5 gap-y-2">
              <a className="link" href={answer.link} target="_blank" rel="noreferrer">{t(lang, "scSite")}</a>
              {answer.phone && <a className="link" href={`tel:${answer.phone}`}>{answer.phone}</a>}
            </p>
            <button type="button" className="btn btn-primary" onClick={leave}>{t(lang, "scBack")}</button>
          </div>
        )}
      </div>
    </section>
  );
}
