import { useState } from "react";
import { ScrollView, View } from "react-native";
import { Road } from "../components/Road";
import { QuestionForm } from "../components/QuestionForm";
import { DeadlineList, day } from "../components/Deadlines";
import { PolicyChanges } from "../components/PolicyChanges";
import { CallNow, People, UrgentReasons } from "../components/SameProblem";
import { StageCard } from "../components/StageCard";
import { Resolution } from "../components/Resolution";
import { DepartmentProgress } from "../components/DepartmentProgress";
import { Guard } from "../components/Login";
import { AskSevak, Button, Card, Field, Header, LinkButton, mark, Notice, T, Top } from "../components/ui";
import { ApiError, api, type Answers, type Grievance } from "../lib/api";
import type { UrgentReason } from "../../../frontend/src/api/types";
import { useCitizen } from "../lib/citizen";
import { named, t, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";
import { color } from "../lib/theme";

const ERRORS: Record<number, Key> = { 401: "loginBadCode", 403: "errProof", 404: "errNotFound", 409: "errState", 410: "loginExpired", 422: "errPhone", 429: "loginTooMany", 503: "loginLater" };
export default function Page() {
  return <Guard><Track /></Guard>;
}

function Track() {
  const [lang] = useLang();
  const [id, setId] = useState("");
  const [proof, setProof] = useState("");
  const [reason, setReason] = useState("");
  const [said, setSaid] = useState(""); // the answer to a department's question
  const [more, setMore] = useState(""); // something new about the case
  const [asksWhy, setAsksWhy] = useState(false);
  const [told, setTold] = useState<{ text: string; call: boolean } | null>(null);
  const [follows, setFollows] = useState(false); // the server said that somebody else reported it first
  const [g, setG] = useState<Grievance | null>(null);
  const [msg, setMsg] = useState<{ key: Key; status: string } | null>(null);
  const [error, setError] = useState<Key | null>(null);
  const [busy, setBusy] = useState(false);
  const [phone, setPhone] = useState("");
  const [otp, setOtp] = useState<string | null>(null); // null until a code was sent
  const [verified, setVerified] = useState<string | null>(null); // the pass a right code gave; "" where no code can be sent
  const status = (v: string) => named(lang, `st_${v}`, v);

  const byCode = Boolean(g && (g.needs_code ?? g.sensitive)); // no phone number is stored with this case
  const me = useCitizen();

  async function run(action: () => Promise<void>, limit: Key = "loginTooMany") {
    setBusy(true); setError(null); setMsg(null); setTold(null);
    try { await action(); } catch (e) {
      if (!(e instanceof ApiError)) setError("errNetwork");
      else if (e.code === "first_citizen_only") setFollows(true);
      else if (e.status === 403) setError(e.twilio ? "loginTrial" : byCode ? "codeWrong" : "errProof");
      else setError(e.status === 429 ? limit : ERRORS[e.status] ?? "errGeneric");
    } finally { setBusy(false); }
  }
  const find = (which = id) => run(async () => { setG(null); setMore(""); setAsksWhy(false); setFollows(false); setProof(""); setPhone(""); setOtp(null); setVerified(null); setG(await api.grievance(which.trim().toUpperCase())); });

  // The login proves whose ordinary case it is; a confidential case is linked to nobody, so its private code does.
  const mine = () => (byCode ? { case_token: proof.trim() } : {});
  // Closing is final, so the citizen's phone has to agree as well.
  const closing = () => ({ ...mine(), phone: me?.phone || phone.trim() || undefined });
  /** Asks for the private code before asking the server. */
  const withCode = (action: () => void) => () => { if (byCode && !proof.trim()) { setMsg(null); setError("codeNeeded"); } else action(); };
  async function finish(status_: string, key: Key) {
    if (!g) return;
    setG(await api.grievance(g.grievance_id));
    setOtp(null); setVerified(null);
    setMsg({ key, status: status_ });
  }
  // First the code; where the server cannot send one, the citizen goes on without.
  const sendCode = () => run(async () => {
    if (!g) return;
    if ((await api.confirmCode(g.grievance_id, closing())).needed) setOtp(""); else setVerified("");
  });
  const verify = () => run(async () => { if (g && otp) { setVerified((await api.confirmVerify(g.grievance_id, { ...closing(), otp })).verified); setOtp(null); } });
  // Then, only for a verified citizen, the decision.
  const decide = (yes: boolean) => {
    if (!yes && reason.trim().length < 3) { setMsg(null); setError("reasonNeeded"); return; }
    void run(async () => {
      if (!g) return;
      const sure = { ...mine(), ...(verified ? { verified } : {}) };
      try {
        const r = yes ? await api.confirmFixed(g.grievance_id, sure) : await api.notFixed(g.grievance_id, { ...sure, reason: reason.trim() });
        await finish(r.status, yes ? "confirmed" : "disputed");
      } catch (e) {
        if (!(e instanceof ApiError) || e.status !== 428) throw e;
        setVerified(null); setError("verifyAgain");
      }
    });
  };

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

  const asked = g?.asked_by_department?.find((q) => !q.answered); // one after the other
  const tell = () => run(async () => {
    if (!g || !asked) return;
    await api.answerDepartment(g.grievance_id, asked.id, { ...mine(), answer: said.trim() });
    setSaid("");
    await finish(g.status, "answerSent");
  });
  /** Sent to, accepted by, or with the supervisor. */
  function where(g: Grievance) {
    const h = g.handover, name = g.department_name?.[lang];
    if (!h || ["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status)) return null;
    if (h.supervisor_decides || g.status === "HUMAN_REVIEW") return <T weight="semibold">{t(lang, "hoSupervisor")}</T>;
    if (!name || !(h.waiting || h.accepted_at)) return null;
    return <T weight="semibold">{t(lang, h.waiting ? "hoSent" : "hoAccepted").replace("{d}", name)}{!h.waiting && h.accepted_at ? `, ${day(h.accepted_at, lang)}` : ""}</T>;
  }

  const remind = () => run(async () => {
    if (!g) return;
    await api.remind(g.grievance_id, mine());
    setMsg({ key: "remindSent", status: g.status });
  }, "remindSoon");

  /** More words for the same case, or that it became urgent: never a second case. */
  const addMore = (reason?: UrgentReason) => run(async () => {
    if (!g) return;
    const r = await api.addUpdate(g.grievance_id, { ...mine(), kind: reason ? "urgent" : "details", ...(reason ? { reason } : {}), text: more.trim(), language: lang });
    setMore(""); setAsksWhy(false);
    setTold({ text: t(lang, !reason ? "smAdded" : r.urgent ? "smUrgentSent" : "smUrgentOnce"), call: r.emergency });
  }, "smSlow");
  const still = () => run(async () => {
    if (!g) return;
    const r = await api.still(g.grievance_id, { language: lang });
    setTold({ text: t(lang, "smStillDone").replace("{id}", r.grievance_id), call: Boolean(r.banner) });
  });
  const follower = follows || g?.my_role === "follower";

  const codeField = byCode && <Field label={t(lang, "caseCode")} value={proof} onChangeText={setProof} autoCapitalize="none" autoCorrect={false} />;

  return (
    <View style={{ flex: 1 }}>
    <Header />
    <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ paddingBottom: 96 }}>
      <Top title={t(lang, "track")}>
        <View style={{ gap: 12, marginTop: 16 }}>
          <Field tone={color.white} label={t(lang, "trackId")} value={id} onChangeText={setId} placeholder="NS-000001" autoCapitalize="characters" autoCorrect={false} returnKeyType="search" onSubmitEditing={() => { if (id.trim()) void find(); }} />
          <Button kind="act" label={t(lang, "trackBtn")} disabled={busy || !id.trim()} onPress={() => void find()} />
          <T tone={color.white}>{t(lang, "trackHint")}</T>
        </View>
      </Top>
      <View style={{ padding: 20, gap: 22 }}>
        {error && <Notice text={t(lang, error)} />}
        {g && (
          <>
            <View>
              <People n={g.people} lang={lang} />
              <T weight="bold" size={30} selectable style={mark}>{g.grievance_id}</T>
              <T weight="semibold">{status(g.status)}{g.deadlines?.rework.length ? "" : `, ${t(lang, "due")} ${day(g.due_at, lang)}`}</T>
              {where(g) ?? (!!g.department_name && <T tone={color.soft}>{t(lang, "withDepartment")}: {g.department_name[lang]}</T>)}
              {!!g.submitted_at && <T tone={color.soft}>{t(lang, "submittedOn")}: {day(g.submitted_at, lang)}</T>}
              {!!g.first_response && !g.first_response.responded_at && <T tone={color.soft}>{t(lang, g.first_response.status === "missed" ? "answerLate" : "answerBy")}: {day(g.first_response.due_at, lang)}</T>}
            </View>
            {!!g.area_incident && <Notice kind="info" icon="people" text={g.area_incident.title} />}
            {!!g.main_case && (
              <View>
                <T weight="semibold">{t(lang, "smMain")}: {status(g.main_case.status)}</T>
                <LinkButton label={g.main_case.grievance_id} disabled={busy} onPress={() => { const main = g.main_case!.grievance_id; setId(main); void find(main); }} />
                {g.main_case.closed_with && <T>{t(lang, "smClosedWith")}</T>}
              </View>
            )}
            {g.stage && (g.stage.reopened > 0 || g.stage.level !== "department") && g.status !== "CLOSED" && <StageCard stage={g.stage} lang={lang} />}
            {!!g.deadlines?.rework.length && <DeadlineList data={g.deadlines} lang={lang} />}
            {!!g.policy_changes?.length && <PolicyChanges changes={g.policy_changes} lang={lang} />}
            <Road status={g.status} />
            {!!g.departments?.length && <DepartmentProgress items={g.departments} lang={lang} day={day} />}
            {msg && <Notice kind="info" text={`${t(lang, msg.key)}: ${status(msg.status)}`} />}
            {!!g.questions?.length && (
              <Card>
                <QuestionForm key={g.questions.map((q) => q.id).join()} questions={g.questions} busy={busy} onSave={(a) => withCode(() => void answer(a))()}>{codeField}</QuestionForm>
              </Card>
            )}
            {asked && (
              <Card>
                <T weight="bold" size={20}>{t(lang, "askedTitle")}</T>
                <T>{asked.question}</T>
                <Field label={t(lang, "askedAnswer")} multiline maxLength={1000} value={said} onChangeText={setSaid} />
                {!g.questions?.length && codeField}
                <Button label={t(lang, "askedSend")} disabled={busy || said.trim().length < 2} onPress={withCode(() => void tell())} />
              </Card>
            )}
            {(g.status === "PROVISIONALLY_CLOSED" || g.history.some((h) => h.to === "PROVISIONALLY_CLOSED")) && (
              <Resolution key={g.grievance_id + g.status} id={g.grievance_id} lang={lang} mine={!byCode} proof={mine} ask={withCode} run={run} />
            )}
            {told?.call && <CallNow lang={lang} />}
            {told && <Notice kind="info" text={told.text} />}
            {follower && ["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status) && (
              <Card>
                {g.status === "PROVISIONALLY_CLOSED" && <T weight="bold" size={22}>{t(lang, "smWait")}</T>}
                <T tone={color.soft}>{t(lang, "smWaitNote")}</T>
                <Button kind="danger" label={t(lang, "smStill")} disabled={busy} onPress={() => void still()} />
              </Card>
            )}
            {!follower && (g.status === "PROVISIONALLY_CLOSED" || g.main_case?.closed_with) && (
              <Card>
                <T weight="bold" size={22}>{t(lang, "isFixed")}</T>
                {verified === null ? (
                  <>
                    <T tone={color.soft}>{t(lang, "verifyFirst")}</T>
                    {codeField}
                    {!me?.phone && <Field label={t(lang, byCode ? "loginPhone" : "trackPhone")} value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" maxLength={16} />}
                    {otp !== null && (
                      <>
                        <Field label={t(lang, "closeCode")} value={otp} onChangeText={(v) => setOtp(v.replace(/\D/g, ""))} keyboardType="number-pad" autoComplete="one-time-code" textContentType="oneTimeCode" maxLength={10} />
                        <Button label={t(lang, "verifyDo")} disabled={busy || otp.length < 4} onPress={() => void verify()} />
                      </>
                    )}
                    <Button kind={otp === null ? "primary" : "quiet"} label={t(lang, otp === null ? "verifySend" : "loginAgain")} disabled={busy} onPress={withCode(() => void sendCode())} />
                  </>
                ) : (
                  <>
                    {!!verified && <Notice kind="info" text={t(lang, "verifyOk")} />}
                    <Field label={t(lang, "disputeReason")} value={reason} onChangeText={setReason} />
                    <Button label={t(lang, "confirmFix")} disabled={busy} onPress={() => decide(true)} />
                    <Button kind="danger" label={t(lang, "disputeFix")} disabled={busy} onPress={() => decide(false)} />
                  </>
                )}
              </Card>
            )}
            {!["PROVISIONALLY_CLOSED", "CLOSED"].includes(g.status) && (
              <>
                {!g.questions?.length && !asked && codeField}
                <Button icon="notifications-outline" label={t(lang, "homeRemind")} disabled={busy} style={{ alignSelf: "flex-start" }} onPress={withCode(() => void remind())} />
                <Card>
                  <T weight="bold" size={20}>{t(lang, "smAddTitle")}</T>
                  <Field label={t(lang, "smAddText")} multiline maxLength={2000} value={more} onChangeText={setMore} />
                  <Button label={t(lang, "smAddSend")} disabled={busy || !more.trim()} onPress={withCode(() => void addMore())} />
                  <Button kind="quiet" icon="alert-circle-outline" label={t(lang, "smUrgent")} disabled={busy} onPress={() => setAsksWhy(!asksWhy)} />
                  {asksWhy && <UrgentReasons lang={lang} busy={busy} onPick={(r) => withCode(() => void addMore(r))()} />}
                </Card>
              </>
            )}
            {g.history.length > 0 && (
              <View style={{ borderTopWidth: 1, borderColor: color.line, paddingTop: 16, gap: 12 }}>
                <T weight="bold">{t(lang, "history")}</T>
                {g.history.map((h, i) => (
                  <View key={i}>
                    {/* As on the website: automatic steps show only their result, and notes exist only in English. */}
                    <T><T weight="semibold">{status(h.to)}</T>{h.actor !== "AI_SYSTEM" && <T tone={color.soft}> ({named(lang, `actor_${h.by_supervisor ? "SUPERVISOR" : h.actor}`, h.actor)})</T>}</T>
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
