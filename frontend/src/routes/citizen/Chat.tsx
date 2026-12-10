import { useEffect, useMemo, useRef, useState } from "react";
import { ApiError, BASE, api, type Draft, type Lang, type SubmitResult, type WhyCardData } from "../../api/client";
import { AudioPlayer } from "../../components/AudioPlayer";
import { LANG_LABELS, t } from "../../i18n";
import { startWavRecorder, type WavHandle } from "../../utils/wavRecorder";
import { DraftCard } from "./DraftCard";
import { WhyCard } from "./WhyCard";

interface Msg {
  from: "citizen" | "assistant";
  text: string;
  audioSrc?: string | null;
  autoPlayOnce?: boolean;
}

const MUTE_KEY = "nyaya.voiceMuted";
const STT_LOCALE: Record<Lang, string> = { mr: "mr-IN", hi: "hi-IN", en: "en-IN" };
const EMERGENCY_KWS = [
  "chest pain", "pain", "bleeding", "accident", "fire", "threat", "heart attack", "unconscious",
  "सीने में दर्द", "दर्द", "खून", "दुर्घटना", "आग", "धमकी",
  "दुखत आहे", "छातीत दुखत", "रक्तस्त्राव", "अपघात", "जीवास धोका",
];
const EMERGENCY_BANNER: Record<Lang, string> = {
  en: "If this is a medical or safety emergency, please call 108 (ambulance) or 112 immediately.",
  hi: "यदि यह आपातकालीन स्थिति है, तो कृपया तुरंत 108 (एम्बुलेंस) या 112 पर कॉल करें।",
  mr: "ही आपत्कालीन परिस्थिती असल्यास, कृपया तात्काळ 108 (रुग्णवाहिका) किंवा 112 वर कॉल करा.",
};

function hasEmergencyKeyword(txt: string): boolean {
  const low = txt.toLowerCase();
  return EMERGENCY_KWS.some((kw) => low.includes(kw));
}

interface SpeechRec {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export function Chat() {
  const [lang, setLang] = useState<Lang>("en");
  const [text, setText] = useState("");
  const [phone, setPhone] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [result, setResult] = useState<SubmitResult | null>(null);
  const [why, setWhy] = useState<WhyCardData | null>(null);
  const [busy, setBusy] = useState(false);
  const [elapsedMs, setElapsedMs] = useState(0);
  const [recording, setRecording] = useState(false);
  const [liveTranscript, setLiveTranscript] = useState("");
  const [muted, setMuted] = useState<boolean>(() => sessionStorage.getItem(MUTE_KEY) === "true");
  const [error, setError] = useState<string | null>(null);
  const recorderRef = useRef<WavHandle | null>(null);
  const speechRef = useRef<SpeechRec | null>(null);
  const speechTextRef = useRef("");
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
    if (!busy) {
      setElapsedMs(0);
      return;
    }
    const t0 = Date.now();
    const id = setInterval(() => setElapsedMs(Date.now() - t0), 100);
    return () => clearInterval(id);
  }, [busy]);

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
    setResult(null);
    setWhy(null);
    setError(null);
    setSessionSeed((s) => s + 1);
  }

  function _assistantAudioSrc(d: Draft): string | null {
    if (d.reply_audio_url) return `${BASE}${d.reply_audio_url}`;
    if (d.reply_audio_b64) return `data:audio/mp3;base64,${d.reply_audio_b64}`;
    return null;
  }

  async function sendText(message: string, opts: { isVoice?: boolean; citizenAudioUrl?: string } = {}) {
    if (!message.trim()) return;
    setBusy(true); setError(null);
    if (!opts.isVoice) {
      setMsgs((m) => [...m, { from: "citizen", text: message }]);
    }
    try {
      const d = await api.draft({
        session_id: sessionId,
        text: message,
        language: lang,
        draft_id: draft?.draft_id,
        ...(opts.isVoice ? { is_voice: true } : {}),
      });
      if (d.language === "mr" || d.language === "hi" || d.language === "en") setLang(d.language);
      setDraft(d);
      const aSrc = _assistantAudioSrc(d);
      setMsgs((m) => [
        ...m,
        ...(opts.isVoice ? [{ from: "citizen" as const, text: `🎤 ${d.transcript || message}`, audioSrc: opts.citizenAudioUrl }] : []),
        { from: "assistant", text: d.reply_text, audioSrc: aSrc, autoPlayOnce: Boolean(aSrc) },
      ]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "network error");
    } finally { setBusy(false); }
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

    // Fallback: upload 16 kHz WAV for server-side GoogleSTT
    setBusy(true); setError(null);
    try {
      const d = await api.draftAudio({ session_id: sessionId, audio: blob, language: lang, draft_id: draft?.draft_id });
      if (d.language === "mr" || d.language === "hi" || d.language === "en") setLang(d.language);
      setDraft(d);
      const aSrc = _assistantAudioSrc(d);
      setMsgs((m) => [
        ...m,
        { from: "citizen", text: d.transcript ? `🎤 ${d.transcript}` : "🎤 [voice]", audioSrc: url },
        { from: "assistant", text: d.reply_text, audioSrc: aSrc, autoPlayOnce: Boolean(aSrc) },
      ]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "network error");
    } finally { setBusy(false); }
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

  async function confirm(opts: { allowUnverified?: boolean; allowHuman?: boolean } = {}) {
    if (!draft) return;
    setBusy(true); setError(null);
    try {
      setResult(await api.submit({
        draft_id: draft.draft_id,
        confirm: true,
        phone: phone.trim() || undefined,
        ...(opts.allowUnverified ? { allow_unverified_location: true } : {}),
        ...(opts.allowHuman ? { allow_human_review: true } : {}),
      }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "network error");
    } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-indigo-100 bg-white px-4 py-3 shadow-sm">
        <h1 className="text-lg font-bold text-indigo-950">{t(lang, "title")}</h1>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={toggleMute}
            aria-label={muted ? t(lang, "unmuteAutoPlay") : t(lang, "muteAutoPlay")}
            className="rounded-lg border border-stone-200 bg-stone-50 px-2 py-1 text-xs hover:bg-stone-100"
          >
            {muted ? "🔇" : "🔊"}
          </button>
          <button
            type="button"
            onClick={resetChat}
            aria-label={t(lang, "resetChat")}
            className="rounded-lg border border-stone-200 bg-stone-50 px-2.5 py-1 text-xs font-medium text-slate-700 hover:bg-stone-100"
          >
            {t(lang, "resetChat")}
          </button>
          {(Object.keys(LANG_LABELS) as Lang[]).map((l) => (
            <button key={l} onClick={() => setLang(l)}
              className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${l === lang ? "bg-indigo-900 text-white" : "border border-stone-200 bg-white text-slate-700 hover:bg-stone-50"}`}>{LANG_LABELS[l]}</button>
          ))}
        </div>
      </div>

      {msgs.length === 0 && !result && (
        <div className="mb-3 flex flex-wrap gap-2">
          {(["quick1", "quick2", "quick3"] as const).map((qk) => (
            <button
              key={qk}
              type="button"
              disabled={busy}
              onClick={() => void sendText(t(lang, qk))}
              className="rounded-full border border-indigo-200 bg-white px-3 py-1 text-xs font-medium text-indigo-900 shadow-sm hover:bg-indigo-50"
            >
              {t(lang, qk)}
            </button>
          ))}
        </div>
      )}

      <div className="mb-4 space-y-3">
        {msgs.map((m, i) => (
          <div key={i} className={`flex items-start gap-2 ${m.from === "citizen" ? "justify-end" : "justify-start"}`}>
            {m.from === "assistant" && (
              <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-amber-500 text-xs font-bold text-indigo-950">NS</span>
            )}
            <div className={`max-w-[85%] rounded-2xl p-3 text-sm shadow-sm ${m.from === "citizen" ? "bg-indigo-900 text-white" : "border border-stone-200 border-l-4 border-l-amber-500 bg-white text-slate-900"}`}>
              <p className="leading-relaxed">{m.text}</p>
              {m.audioSrc && (
                <AudioPlayer src={m.audioSrc} lang={lang} autoPlayOnce={Boolean(m.autoPlayOnce)} muted={muted} />
              )}
            </div>
            {m.from === "citizen" && (
              <span className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-indigo-950 text-xs font-bold text-amber-300">C</span>
            )}
          </div>
        ))}
        {busy && (
          <div className="flex items-center gap-2">
            <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-amber-500 text-xs font-bold text-indigo-950">NS</span>
            <div className="rounded-2xl border border-stone-200 bg-white px-3 py-2 text-xs text-slate-600 shadow-sm">
              {t(lang, "typing")} <span className="tabular-nums text-slate-400">{(elapsedMs / 1000).toFixed(1)}s</span>
            </div>
          </div>
        )}
      </div>

      {recording && (
        <div className="mb-3 rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950">
          <strong>🎤 Listening ({STT_LOCALE[lang]}):</strong> {liveTranscript || "…"}
        </div>
      )}

      {!result && (hasEmergencyKeyword(text) || hasEmergencyKeyword(liveTranscript)) && (
        <div role="alert" className="mb-3 rounded-xl border-2 border-red-500 bg-red-50 px-4 py-2.5 text-sm font-bold text-red-900 shadow-sm">
          🚨 {EMERGENCY_BANNER[lang]}
        </div>
      )}

      {!result && (
        <div className="mb-4 flex items-center gap-2 rounded-xl border border-stone-200 bg-white p-2 shadow-sm">
          <textarea className="flex-1 resize-none rounded-lg border border-stone-200 p-2 text-sm focus:border-indigo-500 focus:outline-none" rows={2} value={text} placeholder={t(lang, "placeholder")}
            onChange={(e) => setText(e.target.value)} maxLength={2000} />
          <input ref={fileRef} type="file" accept="audio/*" aria-label={t(lang, "uploadAudio")} className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) void sendAudioBlob(f); }} />
          <button type="button" onClick={toggleMic} disabled={busy}
            aria-label={recording ? t(lang, "stopMic") : t(lang, "mic")}
            className={`flex h-12 min-w-12 items-center justify-center rounded-full px-3 text-xs font-bold shadow-md transition ${recording ? "animate-pulse bg-red-600 text-white" : "bg-amber-500 text-indigo-950 hover:bg-amber-400"}`}>
            {recording ? t(lang, "stopMic") : `🎤 ${t(lang, "mic")}`}
          </button>
          <button type="button" onClick={() => fileRef.current?.click()} disabled={busy || recording}
            title={t(lang, "uploadAudio")}
            aria-label="Upload WAV fallback"
            className="flex h-12 items-center justify-center rounded-xl border border-stone-300 bg-stone-50 px-2.5 text-xs font-medium text-slate-700 hover:bg-stone-100 disabled:opacity-50">
            📎 WAV
          </button>
          <button className="h-12 rounded-xl bg-indigo-900 px-4 text-sm font-semibold text-white hover:bg-indigo-800 disabled:bg-slate-300" disabled={busy || !text.trim()} onClick={send}>
            {t(lang, "send")}
          </button>
        </div>
      )}
      {draft && !result && (
        <>
          <label className="mb-2 block text-sm">{t(lang, "phone")}
            <input className="ml-2 rounded border p-1" value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" maxLength={20} />
          </label>
          <DraftCard
            draft={draft}
            lang={lang}
            onConfirm={() => void confirm()}
            onPickTaluka={(tal) => void sendText(tal)}
            onPickCategory={(cid) => void sendText(cid)}
            onSubmitUnverified={() => void confirm({ allowUnverified: true })}
            onSubmitHumanReview={() => void confirm({ allowHuman: true })}
            busy={busy}
          />
        </>
      )}
      {result && (
        <div className="space-y-2">
          {draft?.emergency && draft?.emergency_banner && (
            <div role="alert" className="rounded-xl border border-red-400 bg-red-50 p-3 text-sm font-semibold text-red-800">
              {draft.emergency_banner}
            </div>
          )}
          <div className="rounded-xl border border-emerald-300 border-t-4 border-t-emerald-600 bg-emerald-50 p-4 shadow-sm">
          <div className="flex items-center justify-between">
            <p className="text-sm font-semibold text-emerald-950">{t(lang, "submitted")}: <strong className="font-mono">{result.grievance_id}</strong></p>
            <span className="rounded-full bg-emerald-700 px-2.5 py-0.5 text-xs font-semibold text-white">{t(lang, `st_${result.status}` as Parameters<typeof t>[1]) || result.status}</span>
          </div>
          {draft?.category_suggestion && (
            <p className="mt-1 text-xs text-emerald-900">{t(lang, "category")}: {draft.category_suggestion.label}</p>
          )}
          {result.department && (
            <p className="mt-1 text-xs text-emerald-900">Department: <strong>{result.department}</strong></p>
          )}
          {result.eta_range && (
            <p className="mt-1 text-xs text-emerald-900">ETA range: {result.eta_range[0]} to {result.eta_range[1]}</p>
          )}
          {result.case_token && (
            <p className="mt-2 rounded border border-amber-300 bg-amber-50 p-2 text-xs text-amber-950">
              {t(lang, "token")}: <code className="font-mono font-bold">{result.case_token}</code>
            </p>
          )}
          <div className="mt-3">
            <button
              type="button"
              onClick={() => void api.why(result.grievance_id).then(setWhy).catch(() => {})}
              className="rounded-lg border border-sky-300 bg-white px-3 py-1 text-xs font-semibold text-indigo-950 hover:bg-sky-50"
            >
              Why this routing?
            </button>
          </div>
          </div>
          {why && <WhyCard data={why} />}
        </div>
      )}
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  );
}
