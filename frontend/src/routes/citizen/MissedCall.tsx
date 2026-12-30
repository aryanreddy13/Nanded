import { SevaSathi } from "./SevaSathi";
import { useEffect, useRef, useState } from "react";
import { citizen, ApiError, BASE, api, type CallAnswer, type CallTurn, type Help, type QuestionChoices } from "../../api/client";
import { AudioPlayer } from "../../components/AudioPlayer";
import { Choices, GuessAnswer } from "../../components/Choices";
import { Emergency } from "../../components/Emergency";
import { Icon } from "../../components/Icon";
import { LangPicker } from "../../components/LangPicker";
import { People } from "../../components/SameProblem";
import { Receipt } from "../../components/Receipt";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { startWavRecorder, type WavHandle } from "../../utils/wavRecorder";

interface Line { from: "citizen" | "assistant"; text: string; audio?: string | null; again?: boolean; ref?: string; key?: Key; id?: string; words?: string }
type Shown = { text: string } & Pick<Line, "key" | "id">;

const src = (b64?: string | null) => (b64 ? `data:audio/mp3;base64,${b64}` : null);

export function MissedCall() {
  return import.meta.env.VITE_USE_SIMULATED_CALL !== "true"
    ? <SevaSathi /> : <SimulatedMissedCall />;
}

/** Simulates the callback after a missed call: no real phone line is involved. */
function SimulatedMissedCall() {
  const [lang, setLang] = useLang();
  const [phone, setPhone] = useState(citizen.get()?.phone ?? "");
  const [text, setText] = useState("");
  const [callId, setCallId] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [ready, setReady] = useState(false);
  const [choices, setChoices] = useState<QuestionChoices>({});
  const [same, setSame] = useState<CallTurn["same"]>(); // the case that was read out
  const [done, setDone] = useState<CallTurn | null>(null);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<Key | null>(null);
  const [spoken, setSpoken] = useState(lang); // the language the last message was said in
  const [urgent, setUrgent] = useState<{ draftId: string; help?: Help | null } | null>(null);
  const recorder = useRef<WavHandle | null>(null);

  async function run(action: () => Promise<void>, refused: Key = "errGeneric") {
    setBusy(true); setError(null);
    try { await action(); } catch (e) {
      setError(e instanceof ApiError ? (e.status === 422 ? refused : "errGeneric") : "errNetwork");
    } finally { setBusy(false); }
  }

  const call = () => run(async () => {
    const c = await api.missedCall(phone.trim(), lang);
    setCallId(c.session_id);
    setSpoken(lang);
    setLines([{ from: "assistant", text: c.prompt, audio: src(c.prompt_audio_b64), ref: "welcome" }]);
  }, "errPhone");

  const turn = (b: CallAnswer, shown?: Shown) => run(async () => {
    if (!callId) return;
    const r = await api.callTurn(callId, { ...b, language: lang });
    setSpoken(lang);
    const own = r.transcript ?? b.text;
    const said = shown ?? (own ? { text: own, words: own } : null);
    setLines((l) => [...l, ...(said ? [{ from: "citizen" as const, ...said }] : []),
      { from: "assistant", text: r.reply_text, audio: src(r.reply_audio_b64), ref: r.reply_ref }]);
    if (r.emergency && r.draft_id) setUrgent({ draftId: r.draft_id, help: r.help });
    setReady(r.ready_to_confirm ?? false);
    setChoices(r); setSame(r.same);
    if (r.submitted) setDone(r);
    if (b.text) setText("");
  });

  const hearStatus = () => run(async () => {
    if (!callId) return;
    const s = await api.callStatus(callId);
    setLines((l) => [...l, { from: "assistant", text: s.status_text, audio: src(s.status_audio_b64), ref: "status" }]);
  });

  // Language changed during the call: everything said is shown in it and the current message is heard again, once any running step has finished.
  useEffect(() => {
    if (!callId || busy || recording || spoken === lang) return;
    setSpoken(lang);
    void run(async () => {
      const c = await api.callLanguage(callId, lang, [...new Set(lines.flatMap((l) => l.ref ?? []))]);
      setLines((all) => all.map((l, i) => {
        if (i === all.length - 1) return { ...l, text: c.prompt, audio: src(c.prompt_audio_b64), again: false };
        const r = l.ref ? c.replies?.[l.ref] : undefined;
        if (r) return { ...l, text: r.text, audio: l.audio && `${BASE}${r.audio_url}`, again: true };
        if (l.key) return { ...l, text: t(lang, l.key) };
        if (l.id) return { ...l, text: c.labels?.[l.id] ?? l.text };
        return l.words ? { ...l, text: c.words?.[l.words] ?? l.words } : l;
      }));
      setChoices((was) => (c.taluka_options ? c : was));
    });
  }, [callId, busy, recording, spoken, lang]);

  async function toggleMic() {
    if (recorder.current) {
      const audio = recorder.current.stop();
      recorder.current = null;
      setRecording(false);
      await turn({ audio });
      return;
    }
    setError(null);
    try {
      recorder.current = await startWavRecorder();
      setRecording(true);
    } catch { setError("errMic"); }
  }

  return (
    <main lang={lang} className="pb-28 md:pb-16">
      <div className="page-top on-dark">
        <div className="mx-auto max-w-6xl px-5 pt-6 pb-10 md:px-8 md:pt-10 md:pb-14">
          <LangPicker lang={lang} onPick={setLang} />
          <h1 className={`display mt-8 ${callId ? "text-[2.25rem]" : "text-[clamp(2.5rem,6vw,4.5rem)]"}`}>{t(lang, "callTitle")}</h1>
          {!callId && (
            <form className="mt-6 max-w-xl" onSubmit={(e) => { e.preventDefault(); void call(); }}>
              <label className="font-semibold" htmlFor="call-phone">{t(lang, "callPhone")}</label>
              <div className="mt-1.5 flex flex-col gap-3 sm:flex-row">
                <input id="call-phone" className="field min-h-14 border-0 text-[1.25rem] font-semibold" inputMode="tel" autoComplete="tel" maxLength={20}
                  value={phone} onChange={(e) => setPhone(e.target.value)} />
                <button type="submit" disabled={busy || !phone.trim()} className="btn btn-quiet min-h-14 px-7 text-[1.125rem] whitespace-nowrap"><Icon name="phone" />{t(lang, "callStart")}</button>
              </div>
            </form>
          )}
          <p className="mt-3">{t(lang, "callDemo")}</p>
        </div>
      </div>

      <div className="mx-auto max-w-2xl px-5">
        {error && <p role="alert" className="mt-6 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{t(lang, error)}</p>}
        {callId && urgent && (
          <div className="mt-8"><Emergency lang={lang} sessionId={callId} draftId={urgent.draftId} help={urgent.help} phone={phone} onHelp={(help) => setUrgent((u) => u && { ...u, help })} /></div>
        )}

        <div className="mt-8 space-y-6" aria-live="polite">
          {lines.map((l, i) => (
            <div key={`${i}:${l.text}`} className={`arrive ${l.from === "citizen" ? "ml-auto w-fit max-w-[85%] rounded-2xl bg-road px-4 py-3 text-white" : "max-w-[90%]"}`}>
              <p className={l.from === "assistant" ? "text-[1.25rem] leading-snug" : ""}>{l.text}</p>
              {l.audio && <AudioPlayer src={l.audio} lang={lang} autoPlayOnce={!l.again} />}
            </div>
          ))}
        </div>

        {callId && !done && (
          <div className="sheet mt-8 space-y-4 p-5">
            {same && (
              <div className="grid gap-2.5">
                <People n={same.people} lang={lang} />
                {([["same", same.kind === "mine" ? "smDetails" : "smJoin", "btn-primary"], ["i need help", "smHelp", "btn-danger"], ["different", "smDifferent", "btn-quiet"]] as const).map(([words, key, look]) => (
                  <button key={words} type="button" disabled={busy || recording} onClick={() => void turn({ text: words }, { text: t(lang, key), key })} className={`btn w-full ${look}`}>{t(lang, key)}</button>
                ))}
              </div>
            )}
            <GuessAnswer lang={lang} busy={busy || recording} guess={choices.category_guess} onAnswer={(text, label) => void turn({ text }, { text: label, key: text === "no" ? "guessNo" : "guessYes" })} />
            <button type="button" disabled={busy} onClick={() => void toggleMic()}
              className={`btn min-h-16 w-full text-[1.25rem] ${recording ? "bg-red-600 text-white" : "btn-act"}`}>
              <Icon name={recording ? "stop" : "mic"} size={26} />{t(lang, recording ? "stopMic" : "mic")}
            </button>
            <form onSubmit={(e) => { e.preventDefault(); void turn({ text: text.trim() }); }}>
              <label className="font-medium" htmlFor="call-text">{t(lang, "callType")}</label>
              <div className="mt-1 flex gap-2">
                <input id="call-text" className="field min-w-0 flex-1" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
                <button type="submit" disabled={busy || recording || !text.trim()} className="btn btn-quiet">{t(lang, "send")}</button>
              </div>
            </form>
            <Choices key={lines.length} lang={lang} busy={busy || recording} places={choices.taluka_options} categories={choices.category_options}
              onPlace={(id, label) => void turn({ text: id }, { text: label, id })} onCategory={(id, label) => void turn({ text: id }, { text: label, id })}
              onNotListed={choices.allow_unverified_location ? () => void turn({ confirm: true, not_listed: true }) : undefined} />
            {ready && (
              <button type="button" disabled={busy || recording} onClick={() => void turn({ confirm: true })} className="btn btn-primary w-full">{t(lang, "confirm")}</button>
            )}
          </div>
        )}

        {done?.grievance_id && (
          <div className="mt-8">
            <Receipt id={done.grievance_id} token={done.case_token} lang={lang} people={done.people}>
              <button type="button" disabled={busy} onClick={() => void hearStatus()} className="btn btn-primary"><Icon name="sound" />{t(lang, "callStatus")}</button>
            </Receipt>
          </div>
        )}
      </div>
    </main>
  );
}
