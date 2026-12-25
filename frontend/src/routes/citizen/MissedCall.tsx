import { useRef, useState } from "react";
import { ApiError, api, type CallTurn } from "../../api/client";
import { AudioPlayer } from "../../components/AudioPlayer";
import { LangPicker } from "../../components/LangPicker";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { startWavRecorder, type WavHandle } from "../../utils/wavRecorder";

interface Line { from: "citizen" | "assistant"; text: string; audio?: string | null }

const src = (b64: string) => `data:audio/mp3;base64,${b64}`;

/** Simulates the callback after a missed call: no real phone line is involved. */
export function MissedCall() {
  const [lang, setLang] = useLang();
  const [phone, setPhone] = useState("");
  const [text, setText] = useState("");
  const [callId, setCallId] = useState<string | null>(null);
  const [lines, setLines] = useState<Line[]>([]);
  const [ready, setReady] = useState(false);
  const [done, setDone] = useState<CallTurn | null>(null);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<Key | null>(null);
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
    setLines([{ from: "assistant", text: c.prompt, audio: c.prompt_audio_b64 }]);
  }, "errPhone");

  const turn = (b: { text?: string; audio?: Blob; confirm?: boolean }) => run(async () => {
    if (!callId) return;
    const r = await api.callTurn(callId, { ...b, language: lang });
    const said = r.transcript ?? b.text;
    setLines((l) => [...l, ...(said ? [{ from: "citizen" as const, text: said }] : []),
      { from: "assistant", text: r.reply_text, audio: r.reply_audio_b64 }]);
    setReady(r.ready_to_confirm ?? false);
    if (r.submitted) setDone(r);
    if (b.text) setText("");
  });

  const hearStatus = () => run(async () => {
    if (!callId) return;
    const s = await api.callStatus(callId);
    setLines((l) => [...l, { from: "assistant", text: s.status_text, audio: s.status_audio_b64 }]);
  });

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
    <div lang={lang} className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-indigo-950">{t(lang, "callTitle")}</h2>
        <div className="flex gap-1.5"><LangPicker lang={lang} onPick={setLang} /></div>
      </div>
      <p className="mb-3 rounded-lg border border-amber-200 bg-amber-50 p-2 text-xs text-amber-950">{t(lang, "callDemo")}</p>

      {!callId && (
        <form className="flex flex-wrap items-end gap-2 rounded-xl border border-stone-200 bg-white p-3 shadow-sm"
          onSubmit={(e) => { e.preventDefault(); void call(); }}>
          <label className="flex-1 text-sm">{t(lang, "callPhone")}
            <input className="mt-1 block w-full rounded-lg border border-stone-200 p-2" inputMode="tel" autoComplete="tel" maxLength={20}
              value={phone} onChange={(e) => setPhone(e.target.value)} />
          </label>
          <button type="submit" disabled={busy || !phone.trim()} className="rounded-lg bg-indigo-900 px-4 py-2 text-sm font-semibold text-white disabled:bg-slate-300">{t(lang, "callStart")}</button>
        </form>
      )}

      <div className="space-y-3" aria-live="polite">
        {lines.map((l, i) => (
          <div key={i} className={`rounded-xl p-3 text-sm shadow-sm ${l.from === "citizen" ? "ml-10 bg-indigo-900 text-white" : "mr-10 border border-stone-200 bg-white"}`}>
            <p>{l.text}</p>
            {l.audio && <AudioPlayer src={src(l.audio)} lang={lang} autoPlayOnce />}
          </div>
        ))}
      </div>

      {callId && !done && (
        <div className="mt-3 space-y-2 rounded-xl border border-stone-200 bg-white p-3 shadow-sm">
          <button type="button" disabled={busy} onClick={() => void toggleMic()}
            className={`w-full rounded-lg py-2 text-sm font-bold ${recording ? "bg-red-600 text-white" : "bg-amber-500 text-indigo-950"}`}>
            {recording ? t(lang, "stopMic") : `🎤 ${t(lang, "mic")}`}
          </button>
          <form className="flex items-end gap-2" onSubmit={(e) => { e.preventDefault(); void turn({ text: text.trim() }); }}>
            <label className="flex-1 text-xs">{t(lang, "callType")}
              <input className="mt-1 block w-full rounded-lg border border-stone-200 p-2 text-sm" maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
            </label>
            <button type="submit" disabled={busy || recording || !text.trim()} className="rounded-lg bg-indigo-900 px-4 py-2 text-sm font-semibold text-white disabled:bg-slate-300">{t(lang, "send")}</button>
          </form>
          {ready && (
            <button type="button" disabled={busy || recording} onClick={() => void turn({ confirm: true })}
              className="w-full rounded-lg bg-emerald-700 py-2 text-sm font-semibold text-white disabled:bg-slate-300">{t(lang, "confirm")}</button>
          )}
        </div>
      )}

      {done && (
        <div className="mt-3 rounded-xl border border-emerald-300 bg-emerald-50 p-3 text-sm">
          <p>{t(lang, "submitted")}: <strong className="font-mono">{done.grievance_id}</strong></p>
          {done.case_token && <p className="mt-1">{t(lang, "token")}: <code className="font-bold">{done.case_token}</code></p>}
          <button type="button" disabled={busy} onClick={() => void hearStatus()} className="mt-2 rounded-lg bg-indigo-900 px-3 py-1.5 text-xs font-semibold text-white">{t(lang, "callStatus")}</button>
        </div>
      )}
      {error && <p role="alert" className="mt-2 text-sm text-red-700">{t(lang, error)}</p>}
    </div>
  );
}
