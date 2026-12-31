import { useEffect, useState } from "react";
import { Linking, View } from "react-native";
import { api, type Answers, type Scheme, type SchemeAnswer } from "../lib/api";
import { t } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";
import { QuestionForm } from "./QuestionForm";
import { Button, Card, LinkButton, Notice, T } from "./ui";

const TONE = { likely: color.roadTint, check: color.marigoldTint, unlikely: color.redTint };

/** After a complaint: a government scheme that may fit, its questions, and what the answers mean. `onOpen` hides the receipt meanwhile. */
export function SchemeOffer({ session, draftId, grievanceId, onOpen }: { session: string; draftId: string; grievanceId: string; onOpen: (open: boolean) => void }) {
  const [lang] = useLang();
  const [scheme, setScheme] = useState<Scheme | null>(null);
  const [open, setOpen] = useState(false);
  const [answer, setAnswer] = useState<SchemeAnswer | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let gone = false;
    // The complaint is already safe: without an answer there is simply nothing to suggest.
    api.scheme({ session_id: session, draft_id: draftId }).then((r) => { if (!gone) setScheme(r.scheme); }).catch(() => {});
    return () => { gone = true; };
  }, [session, draftId]);

  if (!scheme) return null;
  const id = scheme.id;

  const leave = () => { setScheme(null); onOpen(false); };
  const go = (url: string) => { Linking.openURL(url).catch(() => {}); };
  async function check(answers: Answers) {
    setBusy(true); setFailed(false);
    try { setAnswer(await api.schemeCheck({ session_id: session, draft_id: draftId, scheme_id: id, answers })); } catch { setFailed(true); } finally { setBusy(false); }
  }

  return (
    <Card>
      {open && <T weight="semibold">{t(lang, "submitted")}: {grievanceId}</T>}
      <View style={{ gap: 4 }}>
        <T size={14} tone={color.soft}>{t(lang, "scOffer")} ({t(lang, "recommendation")})</T>
        <T weight="bold" size={22}>{scheme.name[lang]}</T>
        <T>{scheme.benefit[lang]}</T>
      </View>
      {!open && <Button label={t(lang, "scMore")} onPress={() => { setOpen(true); onOpen(true); }} />}
      {open && !answer && (
        <QuestionForm questions={scheme.questions} busy={busy} onSave={(a) => void check(a)} title={t(lang, "scQuestions")} note={t(lang, "scQuestionsNote")} save={t(lang, "scCheck")}>
          {failed && <Notice text={t(lang, "errNetwork")} />}
        </QuestionForm>
      )}
      {!answer && <Button kind="quiet" label={t(lang, "scNo")} onPress={leave} />}
      {answer && (
        <>
          <View accessibilityLiveRegion="polite" style={{ backgroundColor: TONE[answer.result], borderRadius: 12, padding: 14, gap: 6 }}>
            <T weight="bold" size={20}>{t(lang, `sc_${answer.result}`)}</T>
            {answer.reasons.map((r) => <T key={r.en}>{r[lang]}</T>)}
          </View>
          <T tone={color.soft}>{t(lang, "scDecides")}</T>
          {answer.result !== "unlikely" && (
            <>
              <View><T weight="bold">{t(lang, "scApply")}</T><T>{answer.apply[lang]}</T></View>
              {answer.tips.map((r) => <T key={r.en}>{r[lang]}</T>)}
              <View><T weight="bold">{t(lang, "scDocuments")}</T>{answer.documents.map((d) => <T key={d.en}>{`• ${d[lang]}`}</T>)}</View>
            </>
          )}
          <LinkButton label={t(lang, "scSite")} onPress={() => go(answer.link)} />
          {!!answer.phone && <LinkButton label={answer.phone} onPress={() => go(`tel:${answer.phone}`)} />}
          <Button label={t(lang, "scBack")} onPress={leave} />
        </>
      )}
    </Card>
  );
}
