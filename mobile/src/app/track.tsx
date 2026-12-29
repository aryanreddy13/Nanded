import { useState } from "react";
import { ScrollView, View } from "react-native";
import { Road } from "../components/Road";
import { QuestionForm } from "../components/QuestionForm";
import { Guard } from "../components/Login";
import { AskSevak, Button, Card, Field, Notice, T, Top } from "../components/ui";
import { ApiError, api, type Answers, type Deadlines, type Grievance } from "../lib/api";
import { useCitizen } from "../lib/citizen";
import { named, t, type Key, type Lang } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";

const ERRORS: Record<number, Key> = { 401: "loginBadCode", 403: "errProof", 404: "errNotFound", 409: "errState", 410: "loginExpired", 422: "errPhone", 429: "loginTooMany", 503: "loginLater" };
const MONTHS: Record<Lang, string[]> = {
  en: ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"],
  hi: ["जनवरी", "फ़रवरी", "मार्च", "अप्रैल", "मई", "जून", "जुलाई", "अगस्त", "सितंबर", "अक्टूबर", "नवंबर", "दिसंबर"],
  mr: ["जानेवारी", "फेब्रुवारी", "मार्च", "एप्रिल", "मे", "जून", "जुलै", "ऑगस्ट", "सप्टेंबर", "ऑक्टोबर", "नोव्हेंबर", "डिसेंबर"],
};
/** Written out here because phones differ in which languages they can format dates in. */
// Dates are Indian calendar days, wherever the phone is: shifted by 5:30 and then read as UTC.
const day = (iso: string, lang: Lang) => { const d = new Date(new Date(iso).getTime() + 330 * 60_000); return `${d.getUTCDate()} ${MONTHS[lang][d.getUTCMonth()]} ${d.getUTCFullYear()}`; };

/** The original deadline of a reopened case and, apart from it, one for every rework; as on the website. */
function DeadlineList({ data, lang }: { data: Deadlines; lang: Lang }) {
  const rows = [
    { key: "original", name: t(lang, "originalDeadline"), start: t(lang, "submittedOn"), ...data.original },
    ...data.rework.map((r) => ({ key: `rework-${r.round}`, name: `${t(lang, "reworkDeadline")}${data.rework.length > 1 ? ` ${r.round}` : ""}`, start: t(lang, "reopenedOn"), ...r })),
  ];
  return (
    <Card>
      <T weight="bold">{t(lang, "deadlines")}</T>
      {rows.map((r) => (
        <View key={r.key}>
          <T weight="semibold">{r.name}: {day(r.due_at, lang)}</T>
          <T tone={color.soft}>{r.start}: {day(r.from, lang)}</T>
          <T weight="semibold" tone={r.status === "missed" ? color.red : undefined}>{named(lang, `dl_${r.status}`, r.status)}</T>
        </View>
      ))}
    </Card>
  );
}

export default function Page() {
  return <Guard><Track /></Guard>;
}

function Track() {
  const [lang] = useLang();
  const [id, setId] = useState("");
  const [proof, setProof] = useState("");
  const [reason, setReason] = useState("");
  const [g, setG] = useState<Grievance | null>(null);
  const [msg, setMsg] = useState<{ key: Key; status: string } | null>(null);
  const [error, setError] = useState<Key | null>(null);
  const [busy, setBusy] = useState(false);
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState<string | null>(null); // null until a code was sent
  const status = (v: string) => named(lang, `st_${v}`, v);

  const byCode = Boolean(g && (g.needs_code ?? g.sensitive)); // no phone number is stored with this case
  const me = useCitizen();

  async function run(action: () => Promise<void>, limit: Key = "loginTooMany") {
    setBusy(true); setError(null); setMsg(null);
    try { await action(); } catch (e) {
      if (!(e instanceof ApiError)) setError("errNetwork");
      else if (e.status === 403) setError(e.twilio ? "loginTrial" : byCode ? "codeWrong" : "errProof");
      else setError(e.status === 429 ? limit : ERRORS[e.status] ?? "errGeneric");
    } finally { setBusy(false); }
  }
  const find = () => run(async () => { setG(null); setProof(""); setPhone(""); setOtp(null); setG(await api.grievance(id.trim().toUpperCase())); });

  // The login proves whose ordinary case it is; a confidential case is linked to nobody, so its private code does.
  const mine = () => (byCode ? { case_token: proof.trim() } : {});
  // Closing is final, so the citizen's phone has to agree as well.
  const closing = () => ({ ...mine(), phone: me?.phone || phone.trim() || undefined });
  /** Asks for the private code before asking the server. */
  const withCode = (action: () => void) => () => { if (byCode && !proof.trim()) { setMsg(null); setError("codeNeeded"); } else action(); };
  async function finish(status_: string, key: Key) {
    if (!g) return;
    setG(await api.grievance(g.grievance_id));
    setOtp(null);
    setMsg({ key, status: status_ });
  }
  const sendCode = () => run(async () => {
    if (!g) return;
    if ((await api.confirmCode(g.grievance_id, closing())).needed) setOtp("");
    else await finish((await api.confirmFixed(g.grievance_id, closing())).status, "confirmed");
  });
  const close = () => run(async () => { if (g && otp) await finish((await api.confirmFixed(g.grievance_id, { ...closing(), otp })).status, "confirmed"); });
  const dispute = () => run(async () => { if (g) await finish((await api.notFixed(g.grievance_id, { ...mine(), reason: reason.trim() || "Issue not resolved" })).status, "disputed"); });

  async function answer(answers: Answers) {
    await run(async () => {
      if (!g) return;
      try { await api.answer(g.grievance_id, { ...mine(), answers }); } catch (e) {
        if (e instanceof ApiError && e.status === 422) { setError("errAnswers"); return; }
        throw e;
      }
      await finish(g.status, "answersSaved");
    });
  }

  const remind = () => run(async () => {
    if (!g) return;
    await api.remind(g.grievance_id, mine());
    setMsg({ key: "remindSent", status: g.status });
  }, "remindSoon");

  const codeField = byCode && <Field label={t(lang, "caseCode")} value={proof} onChangeText={setProof} autoCapitalize="none" autoCorrect={false} />;

  return (
    <View style={{ flex: 1 }}>
    <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ paddingBottom: 96 }}>
      <Top title={t(lang, "track")}>
        <View style={{ gap: 12, marginTop: 16 }}>
          <Field label={t(lang, "trackId")} value={id} onChangeText={setId} placeholder="NS-000001" autoCapitalize="characters" autoCorrect={false} returnKeyType="search" onSubmitEditing={() => { if (id.trim()) void find(); }} />
          <Button label={t(lang, "trackBtn")} disabled={busy || !id.trim()} onPress={() => void find()} />
          <T>{t(lang, "trackHint")}</T>
        </View>
      </Top>
      <View style={{ padding: 20, gap: 22 }}>
        {error && <Notice text={t(lang, error)} />}
        {g && (
          <>
            <View>
              <T weight="bold" size={30} selectable>{g.grievance_id}</T>
              <T weight="semibold">{status(g.status)}{g.deadlines?.rework.length ? "" : `, ${t(lang, "due")} ${day(g.due_at, lang)}`}</T>
              {!!g.department_name && <T tone={color.soft}>{t(lang, "withDepartment")}: {g.department_name[lang]}</T>}
              {!!g.submitted_at && <T tone={color.soft}>{t(lang, "submittedOn")}: {day(g.submitted_at, lang)}</T>}
            </View>
            {!!g.deadlines?.rework.length && <DeadlineList data={g.deadlines} lang={lang} />}
            <Road status={g.status} />
            {msg && <Notice kind="info" text={`${t(lang, msg.key)}: ${status(msg.status)}`} />}
            {!!g.questions?.length && (
              <Card>
                <QuestionForm key={g.questions.map((q) => q.id).join()} questions={g.questions} busy={busy} onSave={(a) => withCode(() => void answer(a))()}>{codeField}</QuestionForm>
              </Card>
            )}
            {g.status === "PROVISIONALLY_CLOSED" && (
              <Card>
                <T weight="bold" size={22}>{t(lang, "isFixed")}</T>
                {codeField}
                {!me?.phone && <Field label={t(lang, byCode ? "loginPhone" : "trackPhone")} value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" maxLength={16} />}
                <Field label={t(lang, "disputeReason")} value={reason} onChangeText={setReason} />
                {otp !== null && (
                  <>
                    <Field label={t(lang, "closeCode")} value={otp} onChangeText={(v) => setOtp(v.replace(/\D/g, ""))} keyboardType="number-pad" autoComplete="one-time-code" textContentType="oneTimeCode" maxLength={10} />
                    <Button label={t(lang, "closeCase")} disabled={busy || otp.length < 4} onPress={() => void close()} />
                  </>
                )}
                <Button kind={otp === null ? "primary" : "quiet"} label={t(lang, otp === null ? "confirmFix" : "loginAgain")} disabled={busy} onPress={withCode(() => void sendCode())} />
                <Button kind="danger" label={t(lang, "disputeFix")} disabled={busy} onPress={withCode(() => void dispute())} />
              </Card>
            )}
            {!["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status) && (
              <>
                {!g.questions?.length && codeField}
                <Button kind="act" icon="notifications-outline" label={t(lang, "homeRemind")} disabled={busy} style={{ alignSelf: "flex-start" }} onPress={withCode(() => void remind())} />
              </>
            )}
            {g.history.length > 0 && (
              <View style={{ borderTopWidth: 1, borderColor: color.line, paddingTop: 16, gap: 12 }}>
                <T weight="bold">{t(lang, "history")}</T>
                {g.history.map((h, i) => (
                  <View key={i}>
                    {/* As on the website: automatic steps show only their result, and notes exist only in English. */}
                    <T><T weight="semibold">{status(h.to)}</T>{h.actor !== "AI_SYSTEM" && <T tone={color.soft}> ({named(lang, `actor_${h.actor}`, h.actor)})</T>}</T>
                    {lang === "en" && h.actor !== "AI_SYSTEM" && !!h.note && <T tone={color.soft}>{h.note}</T>}
                  </View>
                ))}
              </View>
            )}
          </>
        )}
      </View>
    </ScrollView>
    <AskSevak />
    </View>
  );
}
