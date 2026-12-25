import { useEffect, useState } from "react";
import { ScrollView, View } from "react-native";
import { Bubble, saidIn, type Msg, type Shown } from "../components/Bubble";
import { Choices } from "../components/Choices";
import { Emergency } from "../components/Emergency";
import { Receipt } from "../components/Receipt";
import { Button, Card, Field, Notice, T, Top } from "../components/ui";
import { ApiError, api, type CallAnswer, type CallTurn, type Help, type QuestionChoices } from "../lib/api";
import { play, useVoice } from "../lib/audio";
import { t, type Key } from "../lib/i18n";
import { useLang } from "../lib/lang";

/** Simulates the callback after a missed call: no real phone line is involved. */
export default function Call() {
  const [lang] = useLang();
  const [phone, setPhone] = useState("");
  const [text, setText] = useState("");
  const [callId, setCallId] = useState<string | null>(null);
  const [lines, setLines] = useState<Msg[]>([]);
  const [turnInfo, setTurnInfo] = useState<QuestionChoices & { ready?: boolean }>({});
  const [done, setDone] = useState<CallTurn | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Key | null>(null);
  const [spoken, setSpoken] = useState(lang); // the language the last message was said in
  const [urgent, setUrgent] = useState<{ draftId: string; help?: Help | null } | null>(null);
  const { recording, toggle } = useVoice();

  async function run(action: () => Promise<void>, refused: Key = "errGeneric") {
    setBusy(true); setError(null);
    try { await action(); } catch (e) {
      setError(e instanceof ApiError ? (e.status === 422 ? refused : "errGeneric") : "errNetwork");
    } finally { setBusy(false); }
  }

  function heard(message: string, b64: string | null, ref_?: string): Msg {
    const sound = b64 ? { b64 } : null;
    if (sound) play(sound).catch(() => {});
    return { from: "assistant", text: message, sound, ref_ };
  }

  const start = () => run(async () => {
    const c = await api.missedCall(phone.trim(), lang);
    setCallId(c.session_id);
    setSpoken(lang);
    setLines([heard(c.prompt, c.prompt_audio_b64, "welcome")]);
  }, "errPhone");

  const turn = (b: CallAnswer, shown?: Shown) => run(async () => {
    if (!callId) return;
    const r = await api.callTurn(callId, lang, b);
    setSpoken(lang);
    const own = r.transcript ?? b.text;
    const said = shown ?? (own ? { text: own, words: own } : null);
    const reply = heard(r.reply_text, r.reply_audio_b64, r.reply_ref);
    if (r.emergency && r.draft_id) setUrgent({ draftId: r.draft_id, help: r.help });
    setLines((l) => [...l, ...(said ? [{ from: "citizen" as const, ...said, voice: Boolean(b.audio) }] : []), reply]);
    setTurnInfo({ ...r, ready: r.ready_to_confirm });
    if (r.submitted) setDone(r);
    if (b.text) setText("");
  });

  const hearStatus = () => run(async () => {
    if (!callId) return;
    const s = await api.callStatus(callId);
    const line = heard(s.status_text, s.status_audio_b64, "status");
    setLines((l) => [...l, line]);
  });

  // Language changed during the call: everything said is shown in it and the current message is heard again, once any running step has finished.
  useEffect(() => {
    if (!callId || busy || recording || spoken === lang) return;
    setSpoken(lang);
    void run(async () => {
      const c = await api.callLanguage(callId, lang, [...new Set(lines.flatMap((l) => l.ref_ ?? []))]);
      const line = heard(c.prompt, c.prompt_audio_b64, lines.at(-1)?.ref_);
      setLines((l) => [...saidIn(lang, l.slice(0, -1), c), line]);
      if (c.taluka_options) setTurnInfo((was) => ({ ...c, ready: was.ready }));
    });
  }, [callId, busy, recording, spoken, lang]);

  async function speak() {
    setError(null);
    try {
      const audio = await toggle();
      if (audio) await turn({ audio });
    } catch { setError("errMic"); }
  }

  return (
    <ScrollView keyboardShouldPersistTaps="handled" automaticallyAdjustKeyboardInsets contentContainerStyle={{ paddingBottom: 40 }}>
      <Top small={Boolean(callId)} title={t(lang, "callTitle")}>
        {!callId && (
          <View style={{ gap: 12, marginTop: 16 }}>
            <Field label={t(lang, "callPhone")} value={phone} onChangeText={setPhone} keyboardType="phone-pad" autoComplete="tel" maxLength={20} />
            <Button icon="call" label={t(lang, "callStart")} disabled={busy || !phone.trim()} onPress={() => void start()} />
          </View>
        )}
        <T style={{ marginTop: 10 }}>{t(lang, "callDemo")}</T>
      </Top>
      <View style={{ padding: 20, gap: 18 }}>
        {callId && urgent && <Emergency sessionId={callId} draftId={urgent.draftId} help={urgent.help} phone={phone} onHelp={(help) => setUrgent((u) => u && { ...u, help })} />}
        {lines.map((l, i) => <Bubble key={i} {...l} />)}
        {error && <Notice text={t(lang, error)} />}
        {callId && !done && (
          <Card>
            <Button kind={recording ? "stop" : "act"} icon={recording ? "stop" : "mic"} label={t(lang, recording ? "stopMic" : "mic")} disabled={busy} onPress={() => void speak()} style={{ minHeight: 64 }} />
            <Choices choices={turnInfo} busy={busy || recording} onAnswer={(a, shown) => void turn({ text: a }, shown)}
              onNotListed={() => void turn({ confirm: true, not_listed: true })} />
            <Field label={t(lang, "callType")} value={text} onChangeText={setText} maxLength={2000} />
            <Button kind="quiet" label={t(lang, "send")} disabled={busy || recording || !text.trim()} onPress={() => void turn({ text: text.trim() })} />
            {turnInfo.ready && <Button label={t(lang, "confirm")} disabled={busy || recording} onPress={() => void turn({ confirm: true })} />}
          </Card>
        )}
        {done?.grievance_id && (
          <>
            <Receipt id={done.grievance_id} token={done.case_token} />
            <Button icon="volume-high" label={t(lang, "callStatus")} disabled={busy} onPress={() => void hearStatus()} />
          </>
        )}
      </View>
    </ScrollView>
  );
}
