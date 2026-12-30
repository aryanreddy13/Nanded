import { useEffect, useMemo, useRef, useState, type ChangeEvent, type ReactNode } from "react";
import { ApiError, BASE, api, type Draft, type Lang, type PhotoSuggestion, type SameChoice, type SameMatch, type Spot, type SubmitResult, type UrgentReason } from "../../api/client";
import { AudioPlayer } from "../../components/AudioPlayer";
import { RecBadge } from "../../components/Badge";
import { GuessAnswer } from "../../components/Choices";
import { Emergency } from "../../components/Emergency";
import { CameraDialog, hasPageCamera } from "../../components/CameraDialog";
import { Icon, type IconName } from "../../components/Icon";
import { LangPicker } from "../../components/LangPicker";
import { Receipt } from "../../components/Receipt";
import { CallNow, SameCard } from "../../components/SameProblem";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { newId } from "../../utils/newId";
import { startWavRecorder, type WavHandle } from "../../utils/wavRecorder";
import { mayLocate, whereAmI } from "../../utils/whereAmI";
import { useCitizen } from "../../utils/useCitizen";
import { DraftCard } from "./DraftCard";
import { SchemeOffer } from "./SchemeOffer";

interface Msg {
  from: "citizen" | "assistant";
  icon?: IconName;
  image?: string;
  photoMeta?: string;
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
const WEAK_ACCURACY_M = 500;

interface SpeechRec {
  lang: string;
  interimResults: boolean;
  continuous: boolean;
  onresult: ((ev: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null;
  onerror: ((ev?: { error?: string }) => void) | null;
  start: () => void;
  stop: () => void;
}

/** `intro` is shown under the opening screen until the citizen says something. */
export function Chat({ intro, initialText }: { intro?: ReactNode; initialText?: string }) {
  const [lang, setLang] = useLang();
  const [text, setText] = useState(initialText ?? "");
  const [anonymous, setAnonymous] = useState(false);
  const phone = useCitizen()?.phone ?? ""; // proved at login
  const [talukaInput, setTalukaInput] = useState("");
  const [landmarkInput, setLandmarkInput] = useState("");
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [result, setResult] = useState<SubmitResult | null>(null);
  const [atScheme, setAtScheme] = useState(false);
  const [match, setMatch] = useState<SameMatch | null>(null); // a case that may be about the same problem
  const [done, setDone] = useState<{ note?: string; call?: boolean }>({});
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [muted, setMuted] = useState<boolean>(() => sessionStorage.getItem(MUTE_KEY) === "true");
  const [error, setError] = useState<string | null>(null);
  const [cameraOpen, setCameraOpen] = useState(false);
  const [cameraDenied, setCameraDenied] = useState(false);
  const [photoIdeas, setPhotoIdeas] = useState<PhotoSuggestion[]>([]);
  const [spot, setSpot] = useState<Spot | null>(null);
  const [locState, setLocState] = useState<"unknown" | "checking" | "ok" | "weak" | "denied">("unknown");
  const [words, setWords] = useState<Record<string, string>>({});
  const [shownIn, setShownIn] = useState(lang); // the language the conversation is shown in
  const [registerToo, setRegisterToo] = useState(false);
  const asked = useRef(false); // the location, once
  const spotUsed = useRef(false);
  const lastMsg = useRef<HTMLDivElement | null>(null);
  const side = useRef<HTMLDivElement | null>(null);
  const speechRef = useRef<SpeechRec | null>(null);
  const speechBaseRef = useRef("");
  const recorderRef = useRef<WavHandle | null>(null);
  const cameraRef = useRef<HTMLInputElement | null>(null);
  const blobUrlsRef = useRef<string[]>([]);
  const [sessionSeed, setSessionSeed] = useState(0);
  const sessionId = useMemo(() => crypto.randomUUID(), [sessionSeed]);
  const sendKey = useMemo(() => newId(), [sessionSeed]); // the same for every try to send this complaint, so it is registered once
  const [kept, setKept] = useState<boolean | null>(null);

  function revokeAllBlobs() {
    for (const u of blobUrlsRef.current) URL.revokeObjectURL(u);
    blobUrlsRef.current = [];
  }

  useEffect(() => { if (initialText) setText(initialText); }, [initialText]);
  useEffect(() => () => revokeAllBlobs(), []);

  function applySpot(found: Spot | null) {
    setSpot(found);
    if (!found) setLocState("denied");
    else if (found.accuracy_m != null && found.accuracy_m > WEAK_ACCURACY_M) setLocState("weak");
    else setLocState("ok");
  }

  function locate(force = false) {
    if (asked.current && !force) return;
    asked.current = true;
    setLocState("checking");
    void whereAmI(force).then(applySpot);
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
    setMsgs([]);
    setDraft(null);
    setKept(null);
    setPhotoIdeas([]);
    setMatch(null);
    setDone({});
    setResult(null);
    setAtScheme(false);
    setError(null);
    setWords({});
    setTalukaInput("");
    setLandmarkInput("");
    setCameraDenied(false);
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
    setBusy(true); setError(null); setPhotoIdeas([]); setMatch(null);
    try {
      const d = await step();
      if (d.language === "mr" || d.language === "hi" || d.language === "en") setLang(d.language);
      if (d.draft_id) {
        setDraft(d);
        api.tempSaveDraft(d.draft_id, { description: d.description, category_id: d.category_suggestion?.category_id ?? null, taluka: d.location?.taluka ?? null, locality: d.location?.locality ?? null }, sessionId, sendKey)
          .then(() => setKept(true), () => setKept(false));
      }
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
    const core = text.trim();
    if (!core) return;
    const extras = [
      talukaInput.trim() && `Taluka: ${talukaInput.trim()}`,
      landmarkInput.trim() && `Landmark: ${landmarkInput.trim()}`,
    ].filter(Boolean);
    const composed = extras.length ? `${core}. ${extras.join(", ")}` : core;
    setText("");
    setTalukaInput("");
    setLandmarkInput("");
    await sendText(composed);
  }

  /** `live`: taken just now, so the place and time are the photo's. A picture from the gallery may be from anywhere. */
  async function sendPhoto(photo: File, live = true) {
    setBusy(true); setError(null); setPhotoIdeas([]); setCameraDenied(false);
    const url = URL.createObjectURL(photo);
    blobUrlsRef.current.push(url);
    const capturedAt = new Date().toISOString();
    const capSpot = live ? await whereAmI(true) : null;
    if (capSpot) applySpot(capSpot);
    const meta = !live ? t(lang, "fromGallery") : capSpot?.accuracy_m != null
      ? `${t(lang, "locAccuracy")}: ±${Math.round(capSpot.accuracy_m)} m`
      : t(lang, "noLocation");
    setMsgs((m) => [...m, { from: "citizen", text: "", image: url, photoMeta: meta }]);
    try {
      const r = await api.photo({
        session_id: sessionId, photo, language: lang, draft_id: draft?.draft_id,
        ...(capSpot ?? {}), ...(live ? { captured_at: capturedAt } : {}),
      });
      const ref = r.suggestions[0]?.category_id ? `photo_${r.status}:${r.suggestions[0].category_id}` : `photo_${r.status}`;
      setMsgs((m) => [...m, { from: "assistant", text: r.message, ref }]);
      setPhotoIdeas(r.status === "matches" ? [] : r.suggestions);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t(lang, "errNetwork"));
    } finally { setBusy(false); }
  }

  function pickPhoto(e: ChangeEvent<HTMLInputElement>, live: boolean) {
    const f = e.target.files?.[0];
    e.target.value = "";
    if (f) void sendPhoto(f, live);
  }

  /** For browsers that cannot turn speech into words themselves: record, and let the server listen. */
  async function record() {
    try {
      recorderRef.current = await startWavRecorder();
      setError(null);
      setRecording(true);
    } catch {
      setRecording(false);
      setError(t(lang, "errMic"));
    }
  }

  async function sendRecording(audio: Blob) {
    const url = URL.createObjectURL(audio);
    blobUrlsRef.current.push(url);
    locate();
    await ask(() => api.draftAudio({ session_id: sessionId, audio, language: lang, draft_id: draft?.draft_id, ...spot }), (d) => [
      { from: "citizen", icon: "mic", audioSrc: url, ...(d.transcript ? { text: d.transcript, words: d.transcript } : { text: t(lang, "voiceNote"), key: "voiceNote" as const }) },
    ]);
  }

  function toggleMic() {
    if (recording) {
      try { speechRef.current?.stop(); } catch { /* ignore */ }
      speechRef.current = null;
      setRecording(false);
      const recorder = recorderRef.current;
      recorderRef.current = null;
      if (recorder) void sendRecording(recorder.stop());
      return;
    }
    const SR = (window as unknown as { SpeechRecognition?: new () => SpeechRec; webkitSpeechRecognition?: new () => SpeechRec }).SpeechRecognition
      || (window as unknown as { webkitSpeechRecognition?: new () => SpeechRec }).webkitSpeechRecognition;
    if (!SR) {
      void record();
      return;
    }
    try {
      speechBaseRef.current = text.trim();
      const rec = new SR();
      rec.lang = STT_LOCALE[lang];
      rec.interimResults = true;
      rec.continuous = true;
      rec.onresult = (ev) => {
        let combined = "";
        for (let i = 0; i < ev.results.length; i++) combined += ev.results[i][0].transcript + " ";
        const spoken = combined.trim();
        setText([speechBaseRef.current, spoken].filter(Boolean).join(" "));
      };
      rec.onerror = (ev) => {
        if (speechRef.current !== rec) return;
        speechRef.current = null;
        if (ev?.error === "network" || ev?.error === "service-not-allowed" || ev?.error === "language-not-supported") { void record(); return; }
        setRecording(false);
        if (ev?.error !== "no-speech" && ev?.error !== "aborted") setError(t(lang, "errMic"));
      };
      rec.start();
      speechRef.current = rec;
      setError(null);
      setRecording(true);
    } catch {
      setRecording(false);
      setError(t(lang, "errMic"));
    }
  }

  async function confirm(opts: { allowUnverified?: boolean; different?: boolean } = {}) {
    if (!draft) return;
    const unplaced = !draft.ready_to_confirm && Boolean(draft.allow_unverified_location); // "different" after "send without a place"
    setBusy(true); setError(null);
    try {
      // Danger to life waits for no question. If looking fails, the complaint is sent as usual.
      if (!opts.different && !draft.emergency && !draft.shield && !anonymous) {
        const found = await api.same({ session_id: sessionId, draft_id: draft.draft_id, language: lang, phone: phone.trim() || undefined, ...spot }).catch(() => null);
        if (found?.match) { setMatch(found.match); return; }
      }
      const sent = await api.submit({
        draft_id: draft.draft_id,
        confirm: true,
        phone: phone.trim() || undefined,
        ...(anonymous ? { anonymous } : {}),
        idempotency_key: sendKey,
        ...(opts.allowUnverified || unplaced ? { allow_unverified_location: true } : {}),
        ...(opts.different ? { different: true } : {}),
      });
      setMatch(null);
      setDone(sent.resubmission ? { note: t(lang, "smAdded"), call: Boolean(sent.banner) } : {});
      setResult(sent);
    } catch (e) {
      if (e instanceof ApiError && (e.detail as { code?: string } | null)?.code === "questions") {
        // The rules changed after this draft was shown: ask what they now need, and keep the rest.
        await ask(() => api.draftAnswers({ session_id: sessionId, draft_id: draft.draft_id, language: lang, answers: {} }), () => []);
      } else setError(e instanceof ApiError ? e.message : t(lang, "errNetwork"));
    } finally { setBusy(false); }
  }

  /** What the citizen chose about the case that was found. They link themselves; the system never does. */
  async function pick(choice: SameChoice, reason?: UrgentReason) {
    if (!draft || !match) return;
    if (choice === "different") { await confirm({ different: true }); return; }
    const id = match.grievance_id, me = { phone: phone.trim() || undefined, session_id: sessionId, language: lang };
    setBusy(true); setError(null);
    try {
      if (choice === "details" || choice === "urgent") {
        const r = await api.addUpdate(id, { ...me, kind: choice, text: draft.description, ...(reason ? { reason } : {}) });
        setDone({ note: t(lang, choice === "details" ? "smAdded" : r.urgent ? "smUrgentSent" : "smUrgentOnce"), call: r.emergency });
        setResult({ grievance_id: id, status: r.status, people: match.people });
      } else if (choice === "same") {
        const r = await api.join(id, { ...me, draft_id: draft.draft_id });
        setDone({ note: t(lang, "smJoined") });
        setResult({ grievance_id: r.grievance_id, status: r.status, people: r.people });
      } else {
        const r = await api.helpMe(id, { ...me, draft_id: draft.draft_id });
        setDone({ note: t(lang, "smOwn").replace("{id}", r.main_case_id), call: true });
        setResult({ grievance_id: r.grievance_id, status: r.status });
      }
      setMatch(null);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : t(lang, "errNetwork"));
    } finally { setBusy(false); }
  }

  const opening = msgs.length === 0 && !busy && !result;
  const needPlaceFallback = locState === "denied" || locState === "weak";
  const mic = (big: boolean) => (
    <button type="button" onClick={toggleMic} disabled={busy} aria-label={recording ? t(lang, "stopMic") : t(lang, "mic")}
      className={`btn ${big ? "min-h-14 px-5 text-[1.0625rem]" : ""} ${recording ? "bg-red-600 text-white" : "btn-quiet"}`}>
      <Icon name={recording ? "stop" : "mic"} />{recording ? t(lang, "stopMic") : t(lang, "mic")}
    </button>
  );

  const composer = (
    <form className={`bg-white text-ink ${opening ? "rounded-2xl p-4" : "rounded-2xl p-2.5 shadow-[0_-0.5rem_2rem_-1rem_rgb(6_59_44/0.35)]"}`}
      onSubmit={(e) => { e.preventDefault(); void send(); }}>
      {recording && (
        <p role="status" className="mb-2 flex items-center gap-2 px-2 font-medium text-red-600">
          <span className="waiting size-2.5 rounded-full bg-red-600" />{t(lang, "listening")}
        </p>
      )}
      <textarea rows={opening ? 3 : 1} value={text} required={opening} aria-label={t(lang, "placeholder")} placeholder={t(lang, "placeholder")} maxLength={2000}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (!busy) void send(); } }}
        className={`block w-full resize-none rounded-lg px-3 py-2 ${opening ? "text-[1.25rem] leading-snug" : ""}`} />

      {opening && (
        <div className="mt-3 space-y-2.5 border-t border-line pt-3">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-soft">
              {locState === "ok" && spot?.accuracy_m != null && `${t(lang, "locAccuracy")}: ±${Math.round(spot.accuracy_m)} m`}
              {locState === "checking" && t(lang, "locating")}
              {needPlaceFallback && t(lang, "locWeakOrDenied")}
              {locState === "unknown" && t(lang, "locationNote")}
            </span>
            {locState !== "ok" && (
              <button type="button" onClick={() => locate(true)} className="link text-xs">{t(lang, "useLocation")}</button>
            )}
          </div>
          {needPlaceFallback && (
            <div className="grid gap-2 sm:grid-cols-2">
              <label className="text-xs font-medium">{t(lang, "talukaField")}
                <input className="field field-sm mt-1" value={talukaInput} onChange={(e) => setTalukaInput(e.target.value)} maxLength={80} />
              </label>
              <label className="text-xs font-medium">{t(lang, "landmarkField")}
                <input className="field field-sm mt-1" value={landmarkInput} onChange={(e) => setLandmarkInput(e.target.value)} maxLength={120} />
              </label>
            </div>
          )}
        </div>
      )}

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {mic(opening)}
        <button type="button" disabled={busy} className={`btn ${opening ? "min-h-14" : ""} hover:bg-road-tint`}
          onClick={() => (hasPageCamera() ? setCameraOpen(true) : cameraRef.current?.click())}>
          <Icon name="camera" />{t(lang, "takePhoto")}
        </button>
        <input ref={cameraRef} type="file" accept="image/*" capture="environment" hidden onChange={(e) => pickPhoto(e, true)} />
        <label className={`btn ${opening ? "min-h-14" : ""} hover:bg-road-tint focus-within:outline-3 focus-within:outline-road ${busy ? "pointer-events-none opacity-50" : ""}`}>
          <Icon name="image" />{t(lang, "choosePhoto")}
          <input type="file" accept="image/*" disabled={busy} className="sr-only" aria-label={t(lang, "choosePhoto")} onChange={(e) => pickPhoto(e, false)} />
        </label>
        {cameraOpen && <CameraDialog lang={lang} onClose={() => setCameraOpen(false)} onDenied={() => setCameraDenied(true)}
          onPhoto={(p) => { setCameraOpen(false); void sendPhoto(p); }} />}
        <button type="submit" className={`btn ml-auto ${opening ? "btn-act min-h-14 px-7 text-[1.125rem]" : "btn-primary"}`} disabled={busy || !text.trim()}>
          {t(lang, "send")}
        </button>
      </div>
      {cameraDenied && <p role="status" className="mt-2 px-1 text-xs font-medium text-soft">{t(lang, "cameraDeniedNote")}</p>}
      {opening && <p className="mt-2 px-1 text-xs text-soft">{t(lang, "photoNote")}</p>}
    </form>
  );

  const emergency = draft?.emergency && (
    <Emergency lang={lang} sessionId={sessionId} draftId={draft.draft_id} help={draft.help} phone={phone} spot={spot}
      onHelp={(help) => setDraft((d) => d && { ...d, help })} />
  );
  const failure = error && <p role="alert" className="mt-4 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>;

  if (opening) {
    const voiceCopy = lang === "hi"
      ? { title: "सेवा साथी से बात करें", sub: "बोलकर शिकायत दर्ज करें या उसकी स्थिति जानें।", btn: "कॉल शुरू करें", badge: "AI वॉइस सहायक" }
      : lang === "mr"
        ? { title: "सेवा साथीशी बोला", sub: "बोलून तक्रार नोंदवा किंवा तिची स्थिती जाणून घ्या.", btn: "कॉल सुरू करा", badge: "AI व्हॉइस सहाय्यक" }
        : { title: "Talk to Seva Sathi", sub: "Register or track your complaint by speaking.", btn: "Start Voice Call", badge: "AI Voice Assistant" };
    return (
      <main lang={lang}>
        <div className="page-top">
          <div className="mx-auto max-w-6xl space-y-6 px-5 pt-6 pb-10 md:px-8 md:pt-8 md:pb-12">
            <div className="flex flex-wrap items-center gap-4 rounded-2xl border border-line bg-white p-5 shadow-sm">
              <span className="flex size-12 shrink-0 items-center justify-center rounded-xl bg-road text-white">
                <Icon name="mic" size={24} />
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-lg font-bold text-ink">{voiceCopy.title}</h2>
                  <span className="rounded-full bg-road-tint px-2.5 py-0.5 text-xs font-semibold text-road-deep">{voiceCopy.badge}</span>
                </div>
                <p className="mt-0.5 text-sm text-soft">{voiceCopy.sub}</p>
              </div>
              <a href="/call" className="btn btn-primary min-h-12 shrink-0 px-5">
                <Icon name="phone" size={18} />{voiceCopy.btn}
              </a>
            </div>
            <div className="grid gap-x-14 lg:grid-cols-[1.08fr_1fr] lg:items-end">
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
                <div className="on-dark mt-4 flex flex-wrap items-baseline gap-x-5 gap-y-1">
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
          {done.call && <div className="mb-6"><CallNow lang={lang} /></div>}
          <div hidden={atScheme}>
            <Receipt id={result.grievance_id} status={result.status} category={draft?.category_suggestion?.label} token={result.case_token} lang={lang} people={result.people ?? result.same?.people} note={done.note}>
              {result.resubmission && <button type="button" disabled={busy} className="btn btn-quiet" onClick={() => void confirm({ different: true })}>{t(lang, "smDifferent")}</button>}
            </Receipt>
          </div>
          {draft && <SchemeOffer key={result.grievance_id} sessionId={sessionId} draftId={draft.draft_id} grievanceId={result.grievance_id} lang={lang} onOpen={setAtScheme} />}
        </div>
      ) : (
        <div className={draft ? "grid items-start gap-x-12 gap-y-8 lg:grid-cols-[1fr_25rem]" : "mx-auto max-w-2xl"}>
          <div className="flex min-w-0 flex-col lg:min-h-[calc(100dvh-10rem)]">
            <div className="flex-1 space-y-6 py-8" aria-live="polite">
              {msgs.map((m, i) => (
                <div key={i} ref={i === msgs.length - 1 ? lastMsg : undefined} className={`arrive scroll-my-40 ${m.from === "citizen" ? "ml-auto w-fit max-w-[85%] rounded-2xl bg-road px-4 py-3 text-white" : "max-w-[62ch]"}`}>
                  {m.image && (
                    <div>
                      <img src={m.image} alt={t(lang, "yourPhoto")} className="max-h-64 rounded-lg" />
                      {m.photoMeta && <p className="mt-1 text-xs opacity-90">{m.photoMeta}</p>}
                    </div>
                  )}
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
              ) : match ? <SameCard match={match} lang={lang} busy={busy} onPick={(c, why) => void pick(c, why)} /> : <div className={emergency ? "mt-5" : ""}><DraftCard
                draft={draft}
                lang={lang}
                onConfirm={() => void confirm()}
                onPickTaluka={(tal, label) => void sendText(tal, { shown: { text: label, id: tal } })}
                onPickCategory={(cid, label) => void sendText(cid, { shown: { text: label, id: cid } })}
                onWrongCategory={() => void sendText("not this category", { shown: { text: t(lang, "wrongCategoryShown"), key: "wrongCategoryShown" } })}
                onSubmitUnverified={() => void confirm({ allowUnverified: true })}
                words={words}
                kept={kept}
                anonymous={anonymous}
                onAnonymous={setAnonymous}
                onUseLocation={spot ? undefined : () => { asked.current = false; locate(); }}
                onAnswers={(answers) => void ask(() => api.draftAnswers({ session_id: sessionId, draft_id: draft.draft_id, language: lang, answers }), () => [])}
                busy={busy}
              /></div>}
            </div>
          )}
        </div>
      )}
      {result && failure}
    </main>
  );
}
