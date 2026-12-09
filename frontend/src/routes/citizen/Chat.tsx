import { useMemo, useRef, useState } from "react";
import { ApiError, api, type Draft, type Lang, type SubmitResult } from "../../api/client";
import { LANG_LABELS, t } from "../../i18n";
import { DraftCard } from "./DraftCard";

interface Msg { from: "citizen" | "assistant"; text: string; audioB64?: string | null }

export function Chat() {
  const [lang, setLang] = useState<Lang>("en");
  const [text, setText] = useState("");
  const [phone, setPhone] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [result, setResult] = useState<SubmitResult | null>(null);
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const fileRef = useRef<HTMLInputElement | null>(null);
  const sessionId = useMemo(() => crypto.randomUUID(), []);

  async function send() {
    const message = text.trim();
    if (!message) return;
    setBusy(true); setError(null);
    setMsgs((m) => [...m, { from: "citizen", text: message }]);
    setText("");
    try {
      const d = await api.draft({ session_id: sessionId, text: message, language: lang, draft_id: draft?.draft_id });
      setDraft(d);
      setMsgs((m) => [...m, { from: "assistant", text: d.reply_text }]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "network error");
    } finally { setBusy(false); }
  }

  async function sendAudio(blob: Blob) {
    setBusy(true); setError(null);
    try {
      const d = await api.draftAudio({ session_id: sessionId, audio: blob, language: lang, draft_id: draft?.draft_id });
      setDraft(d);
      setMsgs((m) => [
        ...m,
        { from: "citizen", text: d.transcript ? `🎤 ${d.transcript}` : "🎤 [voice]" },
        { from: "assistant", text: d.reply_text, audioB64: d.reply_audio_b64 },
      ]);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "network error");
    } finally { setBusy(false); }
  }

  async function toggleMic() {
    if (recording && recorderRef.current) {
      recorderRef.current.stop();
      setRecording(false);
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === "undefined") {
      fileRef.current?.click();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const chunks: BlobPart[] = [];
      const rec = new MediaRecorder(stream);
      rec.ondataavailable = (ev) => { if (ev.data.size > 0) chunks.push(ev.data); };
      rec.onstop = () => {
        stream.getTracks().forEach((tr) => tr.stop());
        if (chunks.length) void sendAudio(new Blob(chunks, { type: "audio/webm" }));
      };
      recorderRef.current = rec;
      rec.start();
      setRecording(true);
    } catch {
      fileRef.current?.click();
    }
  }

  async function confirm() {
    if (!draft) return;
    setBusy(true); setError(null);
    try {
      setResult(await api.submit({ draft_id: draft.draft_id, confirm: true, phone: phone.trim() || undefined }));
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "network error");
    } finally { setBusy(false); }
  }

  return (
    <div className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex items-center justify-between">
        <h1 className="text-xl font-semibold">{t(lang, "title")}</h1>
        <div className="flex gap-1">
          {(Object.keys(LANG_LABELS) as Lang[]).map((l) => (
            <button key={l} onClick={() => setLang(l)}
              className={`rounded px-2 py-1 text-sm ${l === lang ? "bg-slate-800 text-white" : "bg-white border"}`}>{LANG_LABELS[l]}</button>
          ))}
        </div>
      </div>
      <div className="mb-3 space-y-2">
        {msgs.map((m, i) => (
          <div key={i} className={`rounded-lg p-2 text-sm ${m.from === "citizen" ? "ml-10 bg-sky-100" : "mr-10 bg-white border"}`}>
            <p>{m.text}</p>
            {m.audioB64 && (
              <audio controls className="mt-1 w-full" src={`data:audio/mp3;base64,${m.audioB64}`} />
            )}
          </div>
        ))}
      </div>
      {!result && (
        <div className="mb-3 flex gap-2">
          <textarea className="flex-1 rounded border p-2" rows={2} value={text} placeholder={t(lang, "placeholder")}
            onChange={(e) => setText(e.target.value)} maxLength={2000} />
          <input ref={fileRef} type="file" accept="audio/*" aria-label={t(lang, "uploadAudio")} className="hidden"
            onChange={(e) => { const f = e.target.files?.[0]; if (f) void sendAudio(f); }} />
          <button type="button" onClick={toggleMic} disabled={busy}
            className={`rounded px-3 text-sm border ${recording ? "bg-red-600 text-white" : "bg-white text-slate-800"}`}>
            {recording ? t(lang, "stopMic") : t(lang, "mic")}
          </button>
          <button className="rounded bg-sky-700 px-4 text-white disabled:bg-slate-300" disabled={busy || !text.trim()} onClick={send}>
            {t(lang, "send")}
          </button>
        </div>
      )}
      {draft && !result && (
        <>
          <label className="mb-2 block text-sm">{t(lang, "phone")}
            <input className="ml-2 rounded border p-1" value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" maxLength={20} />
          </label>
          <DraftCard draft={draft} lang={lang} onConfirm={confirm} busy={busy} />
        </>
      )}
      {result && (
        <div className="rounded-lg border border-emerald-300 bg-emerald-50 p-4">
          <p>{t(lang, "submitted")}: <strong>{result.grievance_id}</strong> ({result.status})</p>
          {result.case_token && <p className="mt-2 text-sm">{t(lang, "token")}: <code className="font-mono">{result.case_token}</code></p>}
        </div>
      )}
      {error && <p className="mt-2 text-sm text-red-700">{error}</p>}
    </div>
  );
}
