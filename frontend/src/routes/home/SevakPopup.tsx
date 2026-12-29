import { useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ApiError, api, type Lang, type SevakChatOut } from "../../api/client";
import { GoldenDistrictSeal } from "./PortalLogo";

interface ChatTurn {
  from: "citizen" | "assistant";
  text: string;
  out?: SevakChatOut;
}

const MAX_CHARS = 500;

const POPUP_COPY: Record<Lang, {
  title: string;
  welcome: string;
  chipContact: string;
  chipPortal: string;
  chipStatus: string;
  placeholder: string;
  send: string;
  mic: string;
  micUnsupported: string;
  reset: string;
  call: string;
  close: string;
  thinking: string;
  openFull: string;
  contactReply: string;
  tokenPlaceholder: string;
  tokenSubmit: string;
  actionRegister: string;
  actionTrack: string;
  actionCall: string;
  errFallback: string;
}> = {
  en: {
    title: "Sevak AI",
    welcome: "Welcome to the Nyaya Setu Grievance Portal! Hello, I am your virtual assistant here to help you with grievances, tracking, and portal services. How can I assist you today?",
    chipContact: "Contact Us",
    chipPortal: "Post Grievance",
    chipStatus: "I want to know my Grievance Status",
    placeholder: "Type your message here",
    send: "Send message",
    mic: "Speak message",
    micUnsupported: "Voice typing is not supported in this browser. Please type or use Seva Sathi Call.",
    reset: "Restart conversation",
    call: "Open Seva Sathi Call",
    close: "Close assistant",
    thinking: "Checking…",
    openFull: "Open full view",
    contactReply: "Emergency: 108 Ambulance · 112 Police. For hands free voice assistance, tap the Call icon above to open Seva Sathi Call (/call).",
    tokenPlaceholder: "Private case token",
    tokenSubmit: "Verify",
    actionRegister: "Post Grievance",
    actionTrack: "Track Status",
    actionCall: "Seva Sathi Call",
    errFallback: "Could not reach Sevak AI right now. You can still use Post Grievance, Track Grievance, or Seva Sathi Call.",
  },
  hi: {
    title: "सेवक AI",
    welcome: "न्याय सेतु शिकायत निवारण पोर्टल में आपका स्वागत है। मैं आपका वर्चुअल सहायक हूँ। शिकायत दर्ज करने, स्थिति जानने या पोर्टल जानकारी के लिए मैं आपकी क्या सहायता करूँ?",
    chipContact: "संपर्क करें",
    chipPortal: "शिकायत दर्ज करें",
    chipStatus: "मुझे अपनी शिकायत की स्थिति जाननी है",
    placeholder: "अपना संदेश यहाँ लिखें",
    send: "संदेश भेजें",
    mic: "बोलकर लिखें",
    micUnsupported: "इस ब्राउज़र में वॉइस टाइपिंग उपलब्ध नहीं है। कृपया टाइप करें या सेवा साथी कॉल उपयोग करें।",
    reset: "बातचीत फिर से शुरू करें",
    call: "सेवा साथी कॉल खोलें",
    close: "बंद करें",
    thinking: "जाँच हो रही है…",
    openFull: "पूरा पेज खोलें",
    contactReply: "आपातकालीन: 108 एम्बुलेंस · 112 पुलिस। बोलकर सहायता के लिए ऊपर कॉल आइकन दबाकर सेवा साथी कॉल (/call) खोलें।",
    tokenPlaceholder: "निजी केस टोकन",
    tokenSubmit: "सत्यापित करें",
    actionRegister: "शिकायत दर्ज करें",
    actionTrack: "स्थिति देखें",
    actionCall: "सेवा साथी कॉल",
    errFallback: "अभी सेवक AI से संपर्क नहीं हो सका। आप शिकायत दर्ज करें, स्थिति देखें या सेवा साथी कॉल का उपयोग कर सकते हैं।",
  },
  mr: {
    title: "सेवक AI",
    welcome: "न्याय सेतू तक्रार निवारण पोर्टलवर आपले स्वागत आहे. मी तुमचा व्हर्च्युअल सहाय्यक आहे. तक्रार नोंदणी, स्थिती तपासणी किंवा पोर्टल मदतीसाठी मी कशी मदत करू शकतो?",
    chipContact: "संपर्क साधा",
    chipPortal: "तक्रार नोंदवा",
    chipStatus: "मला माझ्या तक्रारीची स्थिती जाणून घ्यायची आहे",
    placeholder: "तुमचा संदेश येथे लिहा",
    send: "संदेश पाठवा",
    mic: "बोलून लिहा",
    micUnsupported: "या ब्राउझरमध्ये व्हॉइस टायपिंग उपलब्ध नाही. कृपया टाईप करा किंवा सेवा साथी कॉल वापरा.",
    reset: "संभाषण पुन्हा सुरू करा",
    call: "सेवा साथी कॉल उघडा",
    close: "बंद करा",
    thinking: "तपासत आहे…",
    openFull: "पूर्ण पृष्ठ उघडा",
    contactReply: "आपत्कालीन: 108 रुग्णवाहिका · 112 पोलीस. बोलून मदतीसाठी वरील कॉल चिन्ह दाबून सेवा साथी कॉल (/call) उघडा.",
    tokenPlaceholder: "खासगी केस टोकन",
    tokenSubmit: "पडताळणी करा",
    actionRegister: "तक्रार नोंदवा",
    actionTrack: "स्थिती पहा",
    actionCall: "सेवा साथी कॉल",
    errFallback: "आता सेवक AI शी संपर्क साधता आला नाही. तुम्ही तक्रार नोंदवा, स्थिती पहा किंवा सेवा साथी कॉल वापरू शकता.",
  },
};

const SPEECH_LOCALE: Record<Lang, string> = {
  en: "en-IN",
  hi: "hi-IN",
  mr: "mr-IN",
};

interface SpeechRec {
  lang: string;
  interimResults: boolean;
  onresult: ((ev: { results: { [i: number]: { [j: number]: { transcript: string } } } }) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export function SevakPopup({
  open,
  lang,
  onLang,
  onClose,
}: {
  open: boolean;
  lang: Lang;
  onLang: (l: Lang) => void;
  onClose: () => void;
}) {
  const c = POPUP_COPY[lang];
  const navigate = useNavigate();

  const [sessionId, setSessionId] = useState(() => crypto.randomUUID());
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [langMenuOpen, setLangMenuOpen] = useState(false);
  const [micNote, setMicNote] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);
  const recRef = useRef<SpeechRec | null>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns, busy]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open, onClose]);

  useEffect(() => {
    if (!open) {
      recRef.current?.stop();
      setListening(false);
      setLangMenuOpen(false);
    }
  }, [open]);

  useEffect(() => () => recRef.current?.stop(), []);

  async function ask(text: string, opts: { gid?: string; token?: string; hideUser?: boolean } = {}) {
    const clean = text.trim().slice(0, MAX_CHARS);
    if (!clean || busy) return;
    setBusy(true);
    setMicNote(null);
    if (!opts.hideUser) {
      setTurns((prev) => [...prev, { from: "citizen", text: clean }]);
      setInput("");
    }
    try {
      const out = await api.sevakChat({
        session_id: sessionId,
        message: clean,
        language: lang,
        ...(opts.gid ? { grievance_id: opts.gid } : {}),
        ...(opts.token ? { case_token: opts.token } : {}),
      });
      setTurns((prev) => [...prev, { from: "assistant", text: out.reply, out }]);
    } catch (e) {
      const msg = e instanceof ApiError && e.message ? e.message : c.errFallback;
      setTurns((prev) => [...prev, {
        from: "assistant",
        text: msg,
        out: {
          reply: msg,
          language: lang,
          intent: "fallback",
          actions: ["register", "track"],
          needs_token: false,
          token_invalid: false,
          status_restricted: false,
          emergency: false,
          fallback: true,
          demo_data: true,
        },
      }]);
    } finally {
      setBusy(false);
      if (opts.token) setTokenInput("");
    }
  }

  function handleReset() {
    recRef.current?.stop();
    setSessionId(crypto.randomUUID());
    setTurns([]);
    setInput("");
    setTokenInput("");
    setMicNote(null);
  }

  function handleContactChip() {
    setTurns((prev) => [
      ...prev,
      { from: "citizen", text: c.chipContact },
      { from: "assistant", text: c.contactReply },
    ]);
  }

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    void ask(input);
  }

  function toggleMic() {
    if (listening) {
      recRef.current?.stop();
      setListening(false);
      return;
    }
    const w = window as unknown as {
      SpeechRecognition?: new () => SpeechRec;
      webkitSpeechRecognition?: new () => SpeechRec;
    };
    const Ctor = w.SpeechRecognition || w.webkitSpeechRecognition;
    if (!Ctor) {
      setMicNote(c.micUnsupported);
      return;
    }
    setMicNote(null);
    const rec = new Ctor();
    rec.lang = SPEECH_LOCALE[lang];
    rec.interimResults = false;
    rec.onresult = (ev) => {
      const said = ev.results?.[0]?.[0]?.transcript?.trim();
      if (said) setInput((prev) => (prev ? `${prev} ${said}` : said).slice(0, MAX_CHARS));
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  }

  return (
    <section
      className={`ns-chat-popup ${open ? "is-open" : ""}`}
      role="dialog"
      aria-label={c.title}
      aria-hidden={!open}
      lang={lang}
    >
      {/* Blue official header matching reference screenshot */}
      <div className="ns-chat-head">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-white shadow-sm">
            <GoldenDistrictSeal size={34} />
          </div>
          <div className="truncate text-base font-bold text-white">{c.title}</div>
        </div>
        <div className="flex items-center gap-1">
          <Link to="/call" onClick={onClose} className="ns-chat-head-btn" aria-label={c.call} title={c.call}>
            <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.1-8.7A2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z" />
              <path d="M15 3h6v6M21 3l-7 7" />
            </svg>
          </Link>
          <button type="button" onClick={handleReset} className="ns-chat-head-btn" aria-label={c.reset} title={c.reset}>
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5" />
            </svg>
          </button>
          <button type="button" onClick={onClose} className="ns-chat-head-btn" aria-label={c.close} title={c.close}>
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
              <path d="M6 6l12 12M18 6L6 18" />
            </svg>
          </button>
        </div>
      </div>

      {/* Chat message body */}
      <div className="ns-chat-body">
        <div className="ns-chat-bubble-bot">
          {c.welcome}
        </div>

        {/* Initial outlined pill chips matching reference screenshot */}
        {turns.length === 0 && (
          <div className="mt-3 flex flex-wrap gap-2">
            <button type="button" className="ns-chat-chip" onClick={handleContactChip}>
              {c.chipContact}
            </button>
            <button type="button" className="ns-chat-chip" onClick={() => { onClose(); navigate("/citizen"); }}>
              {c.chipPortal}
            </button>
            <button type="button" className="ns-chat-chip" onClick={() => void ask(c.chipStatus)}>
              {c.chipStatus}
            </button>
          </div>
        )}

        {turns.map((turn, idx) => (
          <div key={idx} className={`ns-chat-turn mt-3 flex flex-col ${turn.from === "citizen" ? "items-end" : "items-start"}`}>
            <div className={turn.from === "citizen" ? "ns-chat-bubble-user" : "ns-chat-bubble-bot"}>
              {turn.text}
            </div>

            {turn.out?.status_card && (
              <div className="mt-2 w-full max-w-[90%] rounded-xl border border-[#d6e4f2] bg-[#f8fbff] p-3 text-xs text-[#1f2937]">
                <div className="flex items-center justify-between gap-2 font-bold text-[#1e40af]">
                  <span>{turn.out.status_card.grievance_id}</span>
                  <span>{turn.out.status_card.status_label}</span>
                </div>
                {turn.out.status_card.department && (
                  <div className="mt-1 text-[#4b5563]">{turn.out.status_card.department}</div>
                )}
              </div>
            )}

            {turn.out?.needs_token && turn.out.grievance_id && (
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void ask(`Check ${turn.out!.grievance_id}`, {
                    gid: turn.out!.grievance_id!,
                    token: tokenInput.trim(),
                    hideUser: true,
                  });
                }}
                className="mt-2 flex w-full max-w-[90%] gap-2"
              >
                <input
                  type="text"
                  value={tokenInput}
                  onChange={(e) => setTokenInput(e.target.value)}
                  placeholder={c.tokenPlaceholder}
                  className="flex-1 rounded-lg border border-[#cbd5e1] px-2.5 py-1.5 text-xs focus:border-[#3c7bb9] focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={!tokenInput.trim() || busy}
                  className="rounded-lg bg-[#3c7bb9] px-3 py-1.5 text-xs font-semibold text-white disabled:opacity-50"
                >
                  {c.tokenSubmit}
                </button>
              </form>
            )}

            {turn.out && (turn.out.actions.includes("register") || turn.out.actions.includes("track")) && (
              <div className="mt-2 flex flex-wrap gap-1.5">
                {turn.out.actions.includes("register") && (
                  <button
                    type="button"
                    className="ns-chat-chip"
                    onClick={() => {
                      onClose();
                      navigate("/citizen", turn.out?.carry_text ? { state: { carryText: turn.out.carry_text } } : undefined);
                    }}
                  >
                    {c.actionRegister}
                  </button>
                )}
                {turn.out.actions.includes("track") && (
                  <button type="button" className="ns-chat-chip" onClick={() => { onClose(); navigate("/track"); }}>
                    {c.actionTrack}
                  </button>
                )}
                <button type="button" className="ns-chat-chip" onClick={() => { onClose(); navigate("/call"); }}>
                  {c.actionCall}
                </button>
              </div>
            )}
          </div>
        ))}

        {busy && (
          <div className="ns-chat-turn mt-3 flex items-start" aria-label={c.thinking} role="status">
            <div className="ns-chat-bubble-bot ns-typing">
              <span className="ns-typing-dot" />
              <span className="ns-typing-dot" />
              <span className="ns-typing-dot" />
            </div>
          </div>
        )}

        {micNote && (
          <p className="mt-2 rounded-lg bg-[#fef3c7] px-3 py-2 text-xs text-[#92400e]">{micNote}</p>
        )}

        <div ref={bottomRef} />
      </div>

      {/* Bottom composer bar matching reference screenshot */}
      <div className="ns-chat-foot">
        <div className="relative">
          <button
            type="button"
            className="ns-chat-lang-btn"
            aria-label="Choose chat language"
            aria-expanded={langMenuOpen}
            onClick={() => setLangMenuOpen((v) => !v)}
          >
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#3c7bb9" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M4 5h7M7.5 3v2M6 5c0 4 2 7 5 9M10 5c0 3-1.5 6-4 8" />
              <path d="M13 20l4-9 4 9M14.3 17h5.4" />
            </svg>
            <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="#3c7bb9" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M6 9l6 6 6-6" />
            </svg>
          </button>
          {langMenuOpen && (
            <div className="ns-chat-lang-menu" role="menu">
              {(["en", "mr", "hi"] as Lang[]).map((code) => (
                <button
                  key={code}
                  type="button"
                  role="menuitem"
                  onClick={() => { onLang(code); setLangMenuOpen(false); }}
                  className={`block w-full px-3 py-1.5 text-left text-xs font-semibold hover:bg-[#eef4fa] ${lang === code ? "bg-[#e3eef8] text-[#225d97]" : "text-[#334155]"}`}
                >
                  {code === "en" ? "English" : code === "mr" ? "मराठी" : "हिंदी"}
                </button>
              ))}
            </div>
          )}
        </div>

        <form onSubmit={handleSubmit} className="ns-chat-input-wrap">
          <button
            type="button"
            onClick={toggleMic}
            aria-label={c.mic}
            title={c.mic}
            className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full transition ${listening ? "bg-[#fee2e2] text-[#dc2626]" : "text-[#3c7bb9] hover:bg-[#dde8f3]"}`}
          >
            <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
              <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3" />
            </svg>
          </button>
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder={c.placeholder}
            aria-label={c.placeholder}
            className="min-w-0 flex-1 bg-transparent text-sm text-[#1e293b] placeholder:text-[#6b7280] focus:outline-none"
          />
          <button
            type="submit"
            disabled={busy || !input.trim()}
            aria-label={c.send}
            className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-[#3c7bb9] transition hover:bg-[#dde8f3] disabled:opacity-40"
          >
            <svg width="19" height="19" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
              <path d="M2.01 21L23 12 2.01 3 2 10l15 2-15 2z" />
            </svg>
          </button>
        </form>
      </div>
      <div className="bg-white px-4 pb-2 text-right">
        <Link to="/sevak" onClick={onClose} className="text-[11px] font-semibold text-[#3c7bb9] hover:underline">
          {c.openFull} →
        </Link>
      </div>
    </section>
  );
}
