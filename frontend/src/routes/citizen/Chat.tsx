import { useEffect, useMemo, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import { ApiError, BASE, api, type Draft, type Lang, type PhotoSuggestion, type Spot, type SubmitResult } from "../../api/client";
import { AudioPlayer } from "../../components/AudioPlayer";
import { RecBadge } from "../../components/Badge";
import { GuessAnswer } from "../../components/Choices";
import { Emergency } from "../../components/Emergency";
import { CameraDialog, hasPageCamera } from "../../components/CameraDialog";
import { Icon, type IconName } from "../../components/Icon";
import { LangPicker } from "../../components/LangPicker";
import { Receipt } from "../../components/Receipt";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { startWavRecorder, type WavHandle } from "../../utils/wavRecorder";
import { mayLocate, whereAmI } from "../../utils/whereAmI";
import { DraftCard } from "./DraftCard";

interface Msg {
  from: "citizen" | "assistant";
  icon?: IconName;
  image?: string;
  text: string;
  audioSrc?: string | null;
  autoPlayOnce?: boolean;
  /** How the line is said in another language: a sentence the server knows, a text of this page, or a category or place. */
  ref?: string;
  key?: Key;
  id?: string;
  /** The citizen's own words, as said. */
  words?: string;
}
/** What a tapped answer shows in the conversation. */
type Shown = { text: string } & Pick<Msg, "key" | "id">;

const MUTE_KEY = "nyaya.voiceMuted";
const STT_LOCALE: Record<Lang, string> = { mr: "mr-IN", hi: "hi-IN", en: "en-IN" };

interface SpeechRec {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
}

/** `intro` is shown under the opening screen until the citizen says something. */
export function Chat({ intro }: { intro?: ReactNode }) {
  const [lang, setLang] = useLang();
  const [text, setText] = useState("");
  const [phone, setPhone] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [result, setResult] = useState<SubmitResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState("");
  const [muted, setMuted] = useState<boolean>(() => sessionStorage.getItem(MUTE_KEY) === "true");
  const [error, setError] = useState<string | null>(null);
  const [photoOn, setPhotoOn] = useState(false);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [photoIdeas, setPhotoIdeas] = useState<PhotoSuggestion[]>([]);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [words, setWords] = useState<Record<string, string>>({});
  const [shownIn, setShownIn] = useState(lang); // the language the conversation is shown in
  const [registerToo, setRegisterToo] = useState(false);
  const asked = useRef(false); // the location, once
  const spotUsed = useRef(false);
  const lastMsg = useRef<HTMLDivElement | null>(null);
  const side = useRef<HTMLDivElement | null>(null);
  const recorderRef = useRef<WavHandle | null>(null);
  const speechRef = useRef<SpeechRec | null>(null);
  const speechTextRef = useRef("");
  const cameraRef = useRef<HTMLInputElement | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const blobUrlsRef = useRef<string[]>([]);
  const [sessionSeed, setSessionSeed] = useState(0);
  const sessionId = useMemo(() => crypto.randomUUID(), [sessionSeed]);

  function revokeAllBlobs() {
    for (const u of blobUrlsRef.current) URL.revokeObjectURL(u);
    blobUrlsRef.current = [];
  }

  useEffect(() => () => revokeAllBlobs(), []);

  useEffect(() => {
    api.health().then((h) => setPhotoOn(Boolean(h.photo_check))).catch(() => setPhotoOn(false));
  }, []);

  function locate() {
    if (asked.current) return;
    asked.current = true;
    void whereAmI().then(setSpot);
  }
  useEffect(() => { void mayLocate().then((ok) => { if (ok) locate(); }); }, []);
  useEffect(() => {
    // On a phone the numbers to call stay in sight, above the conversation.
    const calls = draft?.emergency && window.innerWidth < 1024 ? side.current : null;
    (calls ?? lastMsg.current)?.scrollIntoView?.({ block: calls ? "start" : "center", behavior: "smooth" });
  }, [msgs.length]);

  // The location came after the question about the taluka: answer it.
  useEffect(() => {
    if (!spot || spotUsed.current || busy || recording || !draft || draft.help || result || draft.location.taluka || !draft.missing_details.includes("taluka")) return;
    spotUsed.current = true;
    void ask(() => api.draft({ session_id: sessionId, text: "", language: lang, draft_id: draft.draft_id, ...spot }), () => []);
  }, [spot, busy, recording, draft, result]);

  // The language changed: everything already on the page is said again in it.
  useEffect(() => {
    if (shownIn === lang || busy || recording) return;
    setShownIn(lang);
    if (msgs.length === 0) return;
    setBusy(true); setError(null);
    api.language({ session_id: sessionId, language: lang, draft_id: draft?.draft_id, refs: [...new Set(msgs.flatMap((m) => m.ref ?? []))] }).then((r) => {
      if (r.draft) setDraft((d) => d && { ...r.draft!, help: d.help });
      setWords(r.words);
      setPhotoIdeas((all) => all.map((p) => ({ ...p, label: r.labels[p.category_id] ?? p.label })));
      setMsgs((all) => all.map((m) => {
        const again = m.ref ? r.replies[m.ref] : undefined;
        if (again) return { ...m, text: again.text, audioSrc: m.audioSrc && `${BASE}${again.audio_url}`, autoPlayOnce: false };
        if (m.key) return { ...m, text: t(lang, m.key) };
        if (m.id) return { ...m, text: r.labels[m.id] ?? m.text };
        return m.words ? { ...m, text: r.words[m.words] ?? m.words } : m;
      }));
    }).catch(() => setError(t(lang, "errNetwork"))).finally(() => setBusy(false));
  }, [lang, shownIn, busy, recording]);

  function toggleMute() {
    setMuted((m) => {
      const next = !m;
      sessionStorage.setItem(MUTE_KEY, String(next));
      return next;
    });
  }

  function resetChat() {
    revokeAllBlobs();
    setLiveTranscript("");
    setMsgs([]);
    setDraft(null);
    setPhotoIdeas([]);
    setResult(null);
    setError(null);
    setWords({});
    setRegisterToo(false);
    spotUsed.current = false;
    setSessionSeed((s) => s + 1);
  }

  function _assistantAudioSrc(d: Draft): string | null {
    if (d.reply_audio_url) return `${BASE}${d.reply_audio_url}`;
    if (d.reply_audio_b64) return `data:audio/mp3;base64,${d.reply_audio_b64}`;
    return null;
  }

  /** One step of the conversation: `said` is the citizen's side, shown with the answer. */
  async function ask(step: () => Promise<Draft>, said: (d: Draft) => Msg[]) {
    setBusy(true); setError(null); setPhotoIdeas([]);
    try {
      const d = await step();
      if (d.language === "mr" || d.language === "hi" || d.language === "en") setLang(d.language);
      if (d.draft_id) setDraft(d);
      const aSrc = _assistantAudioSrc(d);
      setMsgs((m) => [...m, ...said(d),
        ...(d.reply_text ? [{ from: "assistant" as const, text: d.reply_text, ref: d.reply_ref, audioSrc: aSrc, autoPlayOnce: Boolean(aSrc) }] : [])]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t(lang, "errNetwork"));
    } finally { setBusy(false); }
  }

  async function sendText(message: string, opts: { isVoice?: boolean; citizenAudioUrl?: string; shown?: Shown } = {}) {
    if (!message.trim()) return;
    locate();
    if (!opts.isVoice) setMsgs((m) => [...m, { from: "citizen", ...(opts.shown ?? { text: message, words: message }) }]);
    if (spot) spotUsed.current = true;
    await ask(() => api.draft({
      session_id: sessionId, text: message, language: lang, draft_id: draft?.draft_id, ...spot, ...(opts.isVoice ? { is_voice: true } : {}),
    }), (d) => {
      const words = d.transcript || message;
      return opts.isVoice ? [{ from: "citizen", icon: "mic", text: words, words, audioSrc: opts.citizenAudioUrl }] : [];
    });
  }

  async function send() {
    const message = text.trim();
    if (!message) return;
    setText("");
    await sendText(message);
  }

  async function sendAudioBlob(blob: Blob) {
    const url = URL.createObjectURL(blob);
    blobUrlsRef.current.push(url);
    const spoken = speechTextRef.current.trim();
    speechTextRef.current = "";
    setLiveTranscript("");

    // Fast path: browser Web Speech API already produced a transcript -> send as text immediately
    if (spoken) {
      await sendText(spoken, { isVoice: true, citizenAudioUrl: url });
      return;
    }

    // Fallback: upload 16 kHz WAV for the server to transcribe
    locate();
    await ask(() => api.draftAudio({ session_id: sessionId, audio: blob, language: lang, draft_id: draft?.draft_id, ...spot }), (d) => [
      { from: "citizen", icon: "mic", audioSrc: url, ...(d.transcript ? { text: d.transcript, words: d.transcript } : { text: t(lang, "voiceNote"), key: "voiceNote" as const }) },
    ]);
  }

  async function sendPhoto(photo: File) {
    setBusy(true); setError(null); setPhotoIdeas([]);
    const url = URL.createObjectURL(photo);
    blobUrlsRef.current.push(url);
    setMsgs((m) => [...m, { from: "citizen", text: "", image: url }]);
    try {
      const r = await api.photo({ session_id: sessionId, photo, language: lang, draft_id: draft?.draft_id });
      setMsgs((m) => [...m, { from: "assistant", text: r.message, ref: `photo_${r.status}` }]);
      setPhotoIdeas(r.status === "matches" ? [] : r.suggestions);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t(lang, "errNetwork"));
    } finally { setBusy(false); }
  }

  function pickPhoto(e: ChangeEvent<HTMLInputElement>) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (f) void sendPhoto(f);
  }

  async function toggleMic() {
    if (recording && recorderRef.current) {
      try { speechRef.current?.stop(); } catch { /* ignore */ }
      speechRef.current = null;
      const wavBlob = recorderRef.current.stop();
      recorderRef.current = null;
      setRecording(false);
      await sendAudioBlob(wavBlob);
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || (typeof AudioContext === "undefined" && typeof (window as unknown as { webkitAudioContext?: unknown }).webkitAudioContext === "undefined")) {
      fileRef.current?.click();
      return;
    }
    try {
      speechTextRef.current = "";
      setLiveTranscript("");
      const SR = (window as unknown as { SpeechRecognition?: new () => SpeechRec; webkitSpeechRecognition?: new () => SpeechRec }).SpeechRecognition
        || (window as unknown as { webkitSpeechRecognition?: new () => SpeechRec }).webkitSpeechRecognition;
      if (SR) {
        const rec = new SR();
        rec.lang = STT_LOCALE[lang];
        rec.interimResults = true;
        rec.continuous = true;
        rec.onresult = (ev) => {
          let combined = "";
          for (let i = 0; i < ev.results.length; i++) combined += ev.results[i][0].transcript + " ";
          const trimmed = combined.trim();
          speechTextRef.current = trimmed;
          setLiveTranscript(trimmed);
        };
        rec.onerror = () => {};
        rec.start();
        speechRef.current = rec;
      }
      recorderRef.current = await startWavRecorder();
      setRecording(true);
    } catch {
      fileRef.current?.click();
    }
  }

  async function confirm(opts: { allowUnverified?: boolean } = {}) {
    if (!draft) return;
    setBusy(true); setError(null);
    try {
      setResult(await api.submit({
        draft_id: draft.draft_id,
        confirm: true,
        phone: phone.trim() || undefined,
        ...(opts.allowUnverified ? { allow_unverified_location: true } : {}),
      }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t(lang, "errNetwork"));
    } finally { setBusy(false); }
  }

  const opening = msgs.length === 0 && !busy && !result;
  const mic = (big: boolean) => (
    <button type="button" onClick={toggleMic} disabled={busy} aria-label={recording ? t(lang, "stopMic") : t(lang, "mic")}
      className={`btn ${big ? "min-h-14 px-6 text-[1.125rem]" : ""} ${recording ? "bg-red-600 text-white" : opening ? "btn-primary" : "btn-act"}`}>
      <Icon name={recording ? "stop" : "mic"} />{recording ? t(lang, "stopMic") : t(lang, "mic")}
    </button>
  );

  const composer = (
    <form className={`bg-white ${opening ? "rounded-2xl p-3 md:p-4" : "rounded-2xl p-2.5 shadow-[0_-0.5rem_2rem_-1rem_rgb(6_59_44/0.35)]"}`}
      onSubmit={(e) => { e.preventDefault(); void send(); }}>
      {recording && (
        <p role="status" className="mb-2 flex items-center gap-2 px-2 font-medium">
          <span className="waiting size-2.5 rounded-full bg-red-600" />{liveTranscript || t(lang, "listening")}
        </p>
      )}
      <textarea rows={opening ? 3 : 1} value={text} aria-label={t(lang, "placeholder")} placeholder={t(lang, "placeholder")} maxLength={2000}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (!busy) void send(); } }}
        className={`block w-full resize-none rounded-lg px-3 py-2 ${opening ? "text-[1.375rem] leading-snug" : ""}`} />
      <input ref={fileRef} type="file" accept="audio/*" aria-label={t(lang, "uploadAudio")} className="hidden"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) void sendAudioBlob(f); }} />
      <div className="mt-2 flex flex-wrap items-center gap-2">
        {mic(opening)}
        {photoOn && (
          <>
            <button type="button" disabled={busy} className={`btn ${opening ? "min-h-14" : ""} hover:bg-road-tint`}
              onClick={() => (hasPageCamera() ? setCameraOpen(true) : cameraRef.current?.click())}>
              <Icon name="camera" />{t(lang, "takePhoto")}
            </button>
            <input ref={cameraRef} type="file" accept="image/*" capture="environment" hidden onChange={pickPhoto} />
            <label className={`btn ${opening ? "min-h-14" : ""} focus-within:outline-3 focus-within:outline-road ${busy ? "opacity-50" : "hover:bg-road-tint"}`}>
              <Icon name="image" />{t(lang, "choosePhoto")}
              <input type="file" accept=".jpg,.jpeg,.png,.webp" aria-label={t(lang, "choosePhoto")} className="sr-only" disabled={busy} onChange={pickPhoto} />
            </label>
            {cameraOpen && <CameraDialog lang={lang} onClose={() => setCameraOpen(false)}
              onPhoto={(p) => { setCameraOpen(false); void sendPhoto(p); }} />}
          </>
        )}
        <button type="submit" className={`btn ml-auto ${opening ? "btn-act min-h-14 px-7 text-[1.125rem]" : "btn-primary"}`} disabled={busy || !text.trim()}>
          {t(lang, "send")}
        </button>
      </div>
      {opening && <p className="mt-2 px-2 text-xs text-soft">{t(lang, "locationNote")}{photoOn && ` ${t(lang, "photoNote")}`}</p>}
    </form>
  );

  const emergency = draft?.emergency && (
    <Emergency lang={lang} sessionId={sessionId} draftId={draft.draft_id} help={draft.help} phone={phone} spot={spot}
      onHelp={(help) => setDraft((d) => d && { ...d, help })} />
  );
  const failure = error && <p role="alert" className="mt-4 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>;

  if (opening) {
    return (
      <main lang={lang}>
        <div className="bg-marigold">
          <div className="mx-auto grid max-w-6xl gap-x-14 px-5 pt-6 pb-10 md:px-8 md:pt-10 md:pb-14 lg:grid-cols-[1.08fr_1fr] lg:items-end">
            <div className="scroll-out">
              <LangPicker lang={lang} onPick={setLang} />
              <h1 className="display mt-8 text-[clamp(2.75rem,5.4vw,4.5rem)]">
                {t(lang, "heroTitle").split(/(?<=[.।]) /).map((s) => <span key={s} className="rise block">{s} </span>)}
              </h1>
              <p className="mt-4 max-w-[38ch] text-[1.25rem] leading-snug">{t(lang, "heroSub")}</p>
            </div>
            <div className="scroll-out mt-7 lg:mt-0">
              {composer}
              {failure}
              <div className="mt-4 flex flex-wrap items-baseline gap-x-5 gap-y-1">
                <span>{t(lang, "examples")}:</span>
                {(["quick1", "quick2", "quick3"] as const).map((qk) => (
                  <button key={qk} type="button" onClick={() => void sendText(t(lang, qk), { shown: { text: t(lang, qk), key: qk } })}
                    className="min-h-9 text-left font-semibold underline decoration-1 underline-offset-4 hover:decoration-2">
                    {t(lang, qk)}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
        {intro}
      </main>
    );
  }

  return (
    <main lang={lang} className="mx-auto max-w-6xl px-5 pt-5 pb-24 md:px-8 md:pb-6">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-base font-bold">{t(lang, "title")}</h1>
        <button type="button" onClick={toggleMute} aria-label={muted ? t(lang, "unmuteAutoPlay") : t(lang, "muteAutoPlay")} className="btn btn-quiet btn-sm">
          <Icon name={muted ? "mute" : "sound"} />
        </button>
        <button type="button" onClick={resetChat} className="btn btn-quiet btn-sm"><Icon name="plus" size={18} />{t(lang, "resetChat")}</button>
        <LangPicker lang={lang} onPick={setLang} />
      </div>

      {result ? (
        <div className="mx-auto max-w-3xl pt-8">
          {emergency && <div className="mb-6">{emergency}</div>}
          <Receipt id={result.grievance_id} status={result.status} category={draft?.category_suggestion?.label} token={result.case_token} lang={lang} />
        </div>
      ) : (
        <div className={draft ? "grid items-start gap-x-12 gap-y-8 lg:grid-cols-[1fr_25rem]" : "mx-auto max-w-2xl"}>
          <div className="flex min-w-0 flex-col lg:min-h-[calc(100dvh-10rem)]">
            <div className="flex-1 space-y-6 py-8" aria-live="polite">
              {msgs.map((m, i) => (
                <div key={i} ref={i === msgs.length - 1 ? lastMsg : undefined} className={`arrive scroll-my-40 ${m.from === "citizen" ? "ml-auto w-fit max-w-[85%] rounded-2xl bg-road px-4 py-3 text-white" : "max-w-[62ch]"}`}>
                  {m.image && <img src={m.image} alt={t(lang, "yourPhoto")} className="max-h-64 rounded-lg" />}
                  <div className="flex gap-2">
                    {m.icon && <Icon name={m.icon} />}
                    <p className={`min-w-0 break-words ${m.from === "assistant" ? "text-[1.25rem] leading-snug" : ""}`}>{m.text}</p>
                  </div>
                  {m.audioSrc && <AudioPlayer src={m.audioSrc} lang={lang} autoPlayOnce={Boolean(m.autoPlayOnce)} muted={muted} />}
                </div>
              ))}
              {busy && <p className="waiting font-medium text-soft">{t(lang, "typing")}</p>}
              {!busy && photoIdeas.length === 0 && (
                <GuessAnswer lang={lang} busy={busy} guess={draft?.category_guess} onAnswer={(text, label) => void sendText(text, { shown: { text: label, key: text === "no" ? "guessNo" : "guessYes" } })} />
              )}
              {photoIdeas.length > 0 && (
                <div className="flex flex-wrap items-center gap-2">
                  {photoIdeas.map((p) => (
                    <button key={p.category_id} type="button" disabled={busy} onClick={() => void sendText(p.category_id, { shown: { text: p.label, id: p.category_id } })} className="btn btn-quiet btn-sm">
                      {p.label} · {Math.round(p.confidence * 100)}%
                    </button>
                  ))}
                  <RecBadge text={t(lang, "recommendation")} />
                </div>
              )}
              {failure}
            </div>
            <div className="lg:sticky lg:bottom-6">{composer}</div>
          </div>
          {draft && (
            <div ref={side} className={`arrive min-w-0 scroll-mt-4 lg:sticky lg:top-6 lg:pt-8 ${emergency ? "order-first pt-6 lg:order-none" : ""}`}>
              {emergency}
              {draft.help && !registerToo ? (
                <button type="button" className="link mt-5" onClick={() => setRegisterToo(true)}>{t(lang, "registerToo")}</button>
              ) : <div className={emergency ? "mt-5" : ""}><DraftCard
                draft={draft}
                lang={lang}
                onConfirm={() => void confirm()}
                onPickTaluka={(tal, label) => void sendText(tal, { shown: { text: label, id: tal } })}
                onPickCategory={(cid, label) => void sendText(cid, { shown: { text: label, id: cid } })}
                onWrongCategory={() => void sendText("no", { shown: { text: t(lang, "wrongCategoryShown"), key: "wrongCategoryShown" } })}
                onSubmitUnverified={() => void confirm({ allowUnverified: true })}
                words={words}
                onUseLocation={spot ? undefined : () => { asked.current = false; locate(); }}
                busy={busy}
              >
                <label className="font-medium">{t(lang, "phone")}
                  <input className="field mt-1" value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" autoComplete="tel" maxLength={20} />
                </label>
              </DraftCard></div>}
            </div>
          )}
        </div>
      )}
      {result && failure}
    </main>
  );
}
