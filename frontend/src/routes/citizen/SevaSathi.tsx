import { useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { LangPicker } from "../../components/LangPicker";
import { useLang } from "../../i18n/useLang";
import { t } from "../../i18n";
import { CallMeNow, OtherWays } from "./CallMeNow";

const VOICE_BASE = ((import.meta.env.VITE_VOICE_BASE as string | undefined) || "http://127.0.0.1:8001").replace(/\/+$/, "");

const copy = {
  en: {
    title: "Talk to Seva Sathi",
    badge: "AI Voice Assistant",
    lead: "Register or track your complaint by speaking.",
    hint: "Speak Hindi, Marathi or English. There is no form to fill in.",
    note: "Privacy-protected session · API keys remain on the server.",
    start: "Start Voice Call",
    connecting: "Starting secure call session…",
    end: "End / Close Call",
    retry: "Try Again",
    track: "Track by number",
    back: "Back to Register",
    mic: "Tap Start Call inside the panel and allow microphone access.",
    blocked: "Open this page over HTTPS or on localhost in a browser with microphone support.",
    err: "Could not start the Sarvam voice session. Check that the voice service (port 8001) is running.",
    name: "Seva Sathi voice assistant",
  },
  hi: {
    title: "सेवा साथी से बात करें",
    badge: "AI वॉइस सहायक",
    lead: "बोलकर शिकायत दर्ज करें या उसकी स्थिति जानें।",
    hint: "हिंदी, मराठी या अंग्रेज़ी में बोलें। कोई फ़ॉर्म नहीं भरना है।",
    note: "सुरक्षित सेशन · API कुंजी सर्वर पर सुरक्षित रहती है।",
    start: "कॉल शुरू करें",
    connecting: "सुरक्षित कॉल सेशन शुरू हो रहा है…",
    end: "कॉल बंद करें",
    retry: "फिर से कोशिश करें",
    track: "नंबर से स्थिति देखें",
    back: "शिकायत पृष्ठ पर लौटें",
    mic: "नीचे पैनल में कॉल शुरू करें दबाएँ और माइक्रोफ़ोन की अनुमति दें।",
    blocked: "माइक्रोफ़ोन वाले ब्राउज़र में इस पेज को HTTPS या localhost पर खोलें।",
    err: "सरवम वॉइस सेशन शुरू नहीं हो सका। जाँचें कि वॉइस सर्विस (port 8001) चल रही है।",
    name: "सेवा साथी आवाज़ सहायक",
  },
  mr: {
    title: "सेवा साथीशी बोला",
    badge: "AI व्हॉइस सहाय्यक",
    lead: "बोलून तक्रार नोंदवा किंवा तिची स्थिती जाणून घ्या.",
    hint: "मराठी, हिंदी किंवा इंग्रजीत बोला. कोणताही फॉर्म भरायचा नाही.",
    note: "सुरक्षित सत्र · API की सर्व्हरवर सुरक्षित राहते.",
    start: "कॉल सुरू करा",
    connecting: "सुरक्षित कॉल सत्र सुरू होत आहे…",
    end: "कॉल बंद करा",
    retry: "पुन्हा प्रयत्न करा",
    track: "क्रमांकाने स्थिती पहा",
    back: "नोंदणी पानावर परत जा",
    mic: "खालील पॅनलमध्ये कॉल सुरू करा दाबा आणि मायक्रोफोनची परवानगी द्या.",
    blocked: "मायक्रोफोन असलेल्या ब्राउझरमध्ये हे पान HTTPS किंवा localhost वर उघडा.",
    err: "सरवम व्हॉइस सत्र सुरू करता आले नाही. व्हॉइस सेवा (port 8001) सुरू असल्याची खात्री करा.",
    name: "सेवा साथी आवाज सहाय्यक",
  },
};

export function SevaSathi() {
  const [lang, setLang] = useLang();
  const [callUrl, setCallUrl] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const startRef = useRef<HTMLButtonElement>(null);
  const frameRef = useRef<HTMLIFrameElement>(null);
  const inFlightRef = useRef(false);
  const c = copy[lang];
  const supported = window.isSecureContext && !!navigator.mediaDevices?.getUserMedia;

  async function openCall() {
    if (inFlightRef.current || busy || callUrl) return;
    inFlightRef.current = true;
    setBusy(true);
    setError(null);
    try {
      const res = await fetch(`${VOICE_BASE}/voice/mobile/session`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ language: lang }),
        cache: "no-store",
      });
      if (!res.ok) throw new Error("SESSION_FAILED");
      const data = (await res.json()) as { call_url?: string };
      if (!data?.call_url) throw new Error("NO_CALL_URL");
      setCallUrl(data.call_url);
      requestAnimationFrame(() => frameRef.current?.scrollIntoView({ block: "nearest" }));
    } catch {
      setError(c.err);
    } finally {
      setBusy(false);
      inFlightRef.current = false;
    }
  }

  function closeCall() {
    setCallUrl(null);
    setError(null);
    requestAnimationFrame(() => startRef.current?.focus());
  }

  return (
    <main lang={lang} className="pb-28 md:pb-12">
      <div className="page-top on-dark">
        <div className="mx-auto max-w-6xl px-5 pt-6 pb-10 md:px-8 md:pt-10 md:pb-14">
          <LangPicker lang={lang} onPick={setLang} />
          <div className="mt-6 inline-block rounded-full bg-white/15 px-3 py-1 text-xs font-bold text-white">{c.badge}</div>
          <h1 className="display mt-3 text-[clamp(2.5rem,6vw,4.5rem)]">{c.title}</h1>
          <p className="mt-4 max-w-xl text-xl font-semibold">{c.lead}</p>
        </div>
      </div>
      <div className="mx-auto grid max-w-6xl gap-6 px-5 pt-7 md:px-8 lg:grid-cols-[1.1fr_1fr] lg:items-start">
        <CallMeNow />
        <OtherWays />
      </div>
      <section aria-label={c.name} className="mx-auto max-w-6xl px-5 pt-9 md:px-8">
        <h2 className="text-[1.5rem] font-bold">{t(lang, "onTitle")}</h2>
        <p className="mt-1 max-w-xl text-base">{t(lang, "onNote")} {c.hint}</p>
        <p className="mt-2 text-sm text-soft">{c.note}</p>
        {!supported && <p role="alert" className="mt-4 text-red-600">{c.blocked}</p>}
        {error && <p role="alert" className="mt-4 max-w-xl rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
        <div className="mt-5 flex flex-wrap gap-3">
          {callUrl ? (
            <button type="button" className="btn btn-danger" onClick={closeCall}>
              <Icon name="close" />{c.end}
            </button>
          ) : (
            <button ref={startRef} type="button" disabled={!supported || busy} className="btn btn-quiet" onClick={() => void openCall()}>
              <Icon name="mic" />{busy ? c.connecting : error ? c.retry : c.start}
            </button>
          )}
          <Link className="btn btn-quiet" to="/track"><Icon name="search" />{c.track}</Link>
          <Link className="btn btn-quiet" to="/citizen">{c.back}</Link>
        </div>
        {callUrl && (
          <div className="mt-4 max-w-2xl">
            <p className="mb-2 font-semibold" role="status">{c.mic}</p>
            <iframe
              ref={frameRef}
              title={c.name}
              allow="microphone *; autoplay *"
              className="block w-full scroll-mb-20 overflow-hidden rounded-3xl border border-line bg-[#0d1f19] shadow-lg"
              style={{ height: "clamp(540px, 76dvh, 720px)" }}
              src={callUrl}
              referrerPolicy="no-referrer"
            />
          </div>
        )}
      </section>
    </main>
  );
}
