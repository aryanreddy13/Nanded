import { useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ApiError, api, type SevakChatOut } from "../../api/client";
import { LangPicker } from "../../components/LangPicker";
import { SosPanel } from "../../components/SosPanel";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";

interface ChatTurn {
  from: "citizen" | "assistant";
  text: string;
  out?: SevakChatOut;
}

const MAX_SEVAK_CHARS = 500;

export function SevakAI() {
  const [lang, setLang] = useLang();
  const navigate = useNavigate();
  const sessionId = useMemo(() => crypto.randomUUID(), []);
  const [turns, setTurns] = useState<ChatTurn[]>([]);
  const [input, setInput] = useState("");
  const [tokenInput, setTokenInput] = useState("");
  const [showSos, setShowSos] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement | null>(null);

  async function ask(text: string, opts: { gid?: string; token?: string; hideCitizenBubble?: boolean } = {}) {
    const clean = text.trim().slice(0, MAX_SEVAK_CHARS);
    if (!clean || busy) return;
    setBusy(true);
    setError(null);
    if (!opts.hideCitizenBubble) {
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
      if (out.emergency) setShowSos(true);
      setTurns((prev) => [...prev, { from: "assistant", text: out.reply, out }]);
      bottomRef.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
    } catch (e) {
      const msg = e instanceof ApiError && e.message ? e.message : t(lang, "errNetwork");
      setError(msg);
      // On transport/rate failure, still offer safe fixed menu via SOS / Register / Track
      setTurns((prev) => [...prev, {
        from: "assistant",
        text: msg,
        out: {
          reply: msg, language: lang, intent: "fallback", actions: ["register", "track", "sos"],
          needs_token: false, token_invalid: false, status_restricted: false, emergency: false, fallback: true, demo_data: true,
        },
      }]);
    } finally {
      setBusy(false);
      if (opts.token) setTokenInput("");
    }
  }

  return (
    <main lang={lang} className="pb-28 md:pb-12">
      <div className="bg-marigold">
        <div className="mx-auto max-w-5xl px-5 pt-6 pb-8 md:px-8">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h1 className="display text-[clamp(2rem,4vw,3rem)]">{t(lang, "sevakTitle")}</h1>
            <LangPicker lang={lang} onPick={setLang} />
          </div>
          <p className="mt-2 max-w-[56ch] text-[1.0625rem]">{t(lang, "sevakSub")}</p>
          <p className="mt-1 text-xs font-medium opacity-80">{t(lang, "sevakDemoNote")}</p>
        </div>
      </div>

      <div className="mx-auto max-w-5xl space-y-5 px-5 pt-6 md:px-8">
        {showSos && (
          <SosPanel
            lang={lang}
            sessionId={sessionId}
            spot={null}
          />
        )}

        {turns.length === 0 && (
          <div className="flex flex-wrap gap-2">
            {(["sevakQ1", "sevakQ2", "sevakQ3"] as Key[]).map((qk) => (
              <button
                key={qk}
                type="button"
                disabled={busy}
                onClick={() => void ask(t(lang, qk))}
                className="btn btn-quiet btn-sm"
              >
                {t(lang, qk)}
              </button>
            ))}
          </div>
        )}

        <div className="space-y-4" aria-live="polite">
          {turns.map((m, i) => (
            <div
              key={i}
              className={
                m.from === "citizen"
                  ? "ml-auto w-fit max-w-[85%] rounded-2xl bg-road px-4 py-3 text-white"
                  : "sheet max-w-[68ch] space-y-3 p-4"
              }
            >
              <p className="whitespace-pre-wrap break-words text-[1.0625rem] leading-snug">{m.text}</p>

              {m.out?.status_card && (
                <div className="rounded-xl border border-line bg-road-tint/30 p-3 text-sm space-y-1.5">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <strong>{m.out.status_card.grievance_id}</strong>
                    <span className="font-semibold text-road-deep">{m.out.status_card.status_label}</span>
                  </div>
                  {m.out.status_card.department && (
                    <p>{m.out.status_card.department}{m.out.status_card.taluka ? ` · ${m.out.status_card.taluka}` : ""}</p>
                  )}
                  <p className="text-xs text-soft">
                    {t(lang, "due")} {m.out.status_card.due_at.slice(0, 10)} · {t(lang, "sevakNoPromise")}
                  </p>
                  {m.out.status_card.history.length > 0 && (
                    <ul className="mt-1 space-y-0.5 border-t border-line pt-1.5 text-xs text-soft">
                      {m.out.status_card.history.map((h, j) => (
                        <li key={j}>{h.status_label} · {h.at.slice(0, 10)}</li>
                      ))}
                    </ul>
                  )}
                </div>
              )}

              {m.out?.needs_token && m.out.grievance_id && (
                <form
                  className="flex flex-wrap items-end gap-2 rounded-xl border border-line p-3"
                  onSubmit={(e) => {
                    e.preventDefault();
                    if (!tokenInput.trim()) return;
                    void ask(`Check status ${m.out!.grievance_id}`, {
                      gid: m.out!.grievance_id!,
                      token: tokenInput.trim(),
                      hideCitizenBubble: true,
                    });
                  }}
                >
                  <label className="flex-1 text-xs font-medium">
                    {t(lang, "sevakTokenLabel")}
                    <input
                      type="password"
                      autoComplete="off"
                      className="field field-sm mt-1"
                      value={tokenInput}
                      onChange={(e) => setTokenInput(e.target.value)}
                      maxLength={100}
                    />
                  </label>
                  <button type="submit" disabled={busy || !tokenInput.trim()} className="btn btn-primary btn-sm">
                    {t(lang, "sevakTokenSubmit")}
                  </button>
                </form>
              )}

              {m.out && (m.out.actions.length > 0 || m.out.emergency) && (
                <div className="flex flex-wrap gap-2">
                  {m.out.actions.includes("register") && (
                    <button
                      type="button"
                      className="btn btn-act btn-sm"
                      onClick={() => navigate("/citizen", { state: { carryText: m.out?.carry_text || "" } })}
                    >
                      {t(lang, "sevakRegisterBtn")}
                    </button>
                  )}
                  {m.out.actions.includes("track") && (
                    <button type="button" className="btn btn-quiet btn-sm" onClick={() => navigate("/track")}>
                      {t(lang, "sevakTrackBtn")}
                    </button>
                  )}
                  {(m.out.actions.includes("sos") || m.out.emergency) && (
                    <>
                      <a href="tel:108" className="btn btn-danger btn-sm">{t(lang, "call108")}</a>
                      <a href="tel:112" className="btn btn-danger btn-sm">{t(lang, "call112")}</a>
                      {!showSos && (
                        <button type="button" className="btn btn-danger btn-sm" onClick={() => setShowSos(true)}>
                          {t(lang, "sevakSosBtn")}
                        </button>
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
          ))}
          {busy && <p className="waiting font-medium text-soft">{t(lang, "typing")}</p>}
          {error && <p role="alert" className="text-sm font-medium text-[#8f1c13]">{error}</p>}
          <div ref={bottomRef} />
        </div>

        <form
          className="sheet flex gap-2 p-3"
          onSubmit={(e) => {
            e.preventDefault();
            void ask(input);
          }}
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            maxLength={MAX_SEVAK_CHARS}
            aria-label={t(lang, "sevakPlaceholder")}
            placeholder={t(lang, "sevakPlaceholder")}
            className="field flex-1"
          />
          <button type="submit" disabled={busy || !input.trim()} className="btn btn-primary">
            {t(lang, "sevakSend")}
          </button>
        </form>
      </div>
    </main>
  );
}
