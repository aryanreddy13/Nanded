import { useEffect, useRef, useState } from "react";
import { api, type Help, type Lang, type Spot } from "../api/client";
import { t, type Key } from "../i18n";
import { whereAmI } from "../utils/whereAmI";
import { Icon } from "./Icon";

/** Help first: numbers to call, what the alert reached, and the location sent on its own. Nothing here has to be filled in
 *  or asked for: the alert went out by itself, and only one that failed can be tried again. */
export function Emergency({ lang, sessionId, draftId, help, phone = "", spot = null, onHelp }: {
  lang: Lang; sessionId: string; draftId: string; help?: Help | null; phone?: string; spot?: Spot | null; onHelp: (h: Help) => void;
}) {
  const [step, setStep] = useState<"idle" | "locating" | "noLocation" | "sending" | "added">("idle");
  const [name, setName] = useState("");
  const [number, setNumber] = useState(phone);
  const [bad, setBad] = useState<Key | null>(null);
  const began = useRef(false);

  async function send(more: Partial<Spot> & { name?: string; phone?: string }, after: typeof step = "idle") {
    setBad(null);
    try {
      const h = await api.emergency({ session_id: sessionId, draft_id: draftId, language: lang, ...more });
      onHelp({ ...h, has_location: h.has_location || Boolean(help?.has_location) });
      setStep(after);
    } catch { setStep("idle"); setBad(more.phone ? "errPhone" : "alertFailed"); }
  }

  async function locate(first: boolean) {
    setStep("locating");
    const at = spot ?? await whereAmI();
    const caller = phone.trim() ? { phone: phone.trim() } : {};
    if (at || (first && (caller.phone || help?.state !== "sent"))) await send({ ...at, ...caller }, at ? "idle" : "noLocation");
    else setStep("noLocation");
  }

  useEffect(() => {
    if (began.current || !help || help.state === "off" || help.has_location) return;
    began.current = true;
    void locate(true);
  }, [help]);

  const sent = help?.state === "sent";
  const busy = step === "locating" || step === "sending";
  return (
    <section role="alert" className="rounded-2xl bg-red-600 p-5 text-white md:p-6">
      <h2 className="flex items-center gap-2.5 text-[1.75rem] leading-tight font-bold"><Icon name="alert" size={30} />{t(lang, "emergencyTitle")}</h2>
      <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
        {([["108", "call108"], ["112", "call112"]] as const).map(([n, k]) => (
          <a key={n} href={`tel:${n}`} className="btn min-h-16 bg-white px-4 py-3 text-left text-[1.125rem] leading-snug text-[#8f1c13]"><Icon name="phone" />{t(lang, k)}</a>
        ))}
      </div>
      <div className="mt-4 space-y-1 text-[1.125rem] font-semibold">
        {sent && <p>{t(lang, "alertSent")}: {help.sent_to.map((s) => t(lang, `svc_${s}` as Key)).join(", ")}</p>}
        {(bad || (help && !sent)) && <p>{t(lang, bad ?? (help?.state === "off" || help?.state === "failed" ? "sosNotSent" : "alertFailed"))}</p>}
        {step === "locating" && <p>{t(lang, "locating")}</p>}
        {sent && help.has_location && <p>{t(lang, "located")}</p>}
        {step === "noLocation" && !help?.has_location && <p>{t(lang, "noLocation")}</p>}
        {step === "added" && <p>{t(lang, "detailsSent")}</p>}
      </div>
      {help?.state === "failed" && <button type="button" disabled={busy} onClick={() => void locate(true)} className="btn mt-4 bg-white text-[#8f1c13]">{t(lang, "alertSend")}</button>}
      {sent && !help.has_location && !busy && <button type="button" onClick={() => void locate(false)} className="btn mt-4 bg-white text-[#8f1c13]"><Icon name="pin" />{t(lang, "sendLocation")}</button>}
      {sent && step !== "added" && (
        <form className="mt-5 grid gap-3 border-t border-white/40 pt-4 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); setStep("sending"); void send({ name: name.trim(), phone: number.trim() }, "added"); }}>
          <label className="font-medium">{t(lang, "yourName")}<input className="field mt-1 text-ink" value={name} maxLength={80} autoComplete="name" onChange={(e) => setName(e.target.value)} /></label>
          <label className="font-medium">{t(lang, "phone")}<input className="field mt-1 text-ink" value={number} maxLength={20} inputMode="tel" autoComplete="tel" onChange={(e) => setNumber(e.target.value)} /></label>
          <button type="submit" disabled={busy || !(name.trim() || number.trim())} className="btn bg-white text-[#8f1c13] sm:col-span-2">{t(lang, "sendDetails")}</button>
        </form>
      )}
    </section>
  );
}
