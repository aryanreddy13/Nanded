import { useCallback, useEffect, useState } from "react";
import { ApiError, api, citizen } from "../../api/client";
import { Icon } from "../../components/Icon";
import { t } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { HELPLINE, HELPLINE_SHOWN, callbackError, callbackView, clock, mobileNumber, type CallbackInfo, type CallbackView } from "../../utils/callback";

const LOOK_MS = 20_000;

/** Sarvam rings the citizen's own phone. What is shown about the call comes from the server, which has it from Sarvam. */
export function CallMeNow() {
  const [lang] = useLang();
  const [phone, setPhone] = useState(citizen.get()?.phone ?? "");
  const [consent, setConsent] = useState(false);
  const [asking, setAsking] = useState(false);
  const [view, setView] = useState<CallbackView | null>(null);
  const [now, setNow] = useState(Date.now());
  const [off, setOff] = useState(false);
  const demo = citizen.get()?.phone === ""; // the demo login proved no number

  const look = useCallback(async () => {
    const mine = await api.callbackMine().catch(() => null);
    const next = mine && (mine.retry_after_s ?? 0) > 0 ? callbackView(mine) : null;
    if (next) setView(next);
  }, []);
  useEffect(() => {
    let live = true;
    api.callbackInfo().then((i) => { if (live) setOff(!i.enabled); }, () => {});
    void look();
    return () => { live = false; };
  }, [look]);
  const waiting = view ? view.until > now : false;
  useEffect(() => {
    if (!waiting) return;
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(tick);
  }, [waiting]);
  const open = Boolean(view?.open) && waiting;
  useEffect(() => {
    if (!open) return;
    const again = setInterval(() => void look(), LOOK_MS);
    return () => clearInterval(again);
  }, [open, look]);

  async function ask() {
    if (asking) return;
    setAsking(true); setView(null);
    try { setView(callbackView(await api.callbackRequest(phone, true))); }
    catch (e) { setView(e instanceof ApiError ? callbackError(e.status, e.detail) : callbackError(null, null)); }
    finally { setNow(Date.now()); setAsking(false); }
  }

  const ready = mobileNumber(phone) && consent && !waiting && !off && !demo;
  return (
    <section aria-labelledby="cb-title" className="rounded-3xl border border-line bg-white p-5 md:p-7">
      <div className="flex items-start gap-4">
        <span className="grid size-12 shrink-0 place-items-center rounded-full bg-road text-white"><Icon name="phone" size={24} /></span>
        <div>
          <h2 id="cb-title" className="text-[1.5rem] leading-tight font-bold">{t(lang, "cbTitle")}</h2>
          <p className="mt-0.5 text-sm font-semibold text-road">{t(lang, "cbRecommended")}</p>
        </div>
      </div>
      <p className="mt-4">{t(lang, "cbNote")}</p>
      <form className="mt-5 space-y-4" onSubmit={(e) => { e.preventDefault(); if (ready) void ask(); }}>
        <label className="block font-medium">{t(lang, "cbPhone")}
          <span className="mt-1.5 flex items-center gap-2.5">
            <span className="text-[1.25rem] font-semibold" aria-hidden="true">+91</span>
            <input className="field min-h-14 text-[1.25rem] font-semibold" type="tel" inputMode="tel" autoComplete="tel-national" maxLength={16} value={phone} onChange={(e) => setPhone(e.target.value)} />
          </span>
        </label>
        <label className="flex min-h-11 cursor-pointer items-start gap-3">
          <input type="checkbox" className="mt-1 size-5 shrink-0 accent-road" checked={consent} onChange={(e) => setConsent(e.target.checked)} />
          <span>{t(lang, "cbConsent")}</span>
        </label>
        <button type="submit" className="btn btn-primary min-h-14 w-full text-[1.125rem]" disabled={!ready || asking}>
          <Icon name="phone" />{t(lang, asking ? "cbRequesting" : "cbAsk")}
        </button>
      </form>
      <div role={view?.bad ? "alert" : "status"} className="mt-4">
        {off ? <p className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{t(lang, "cbOff")}</p>
          : demo ? <p className="rounded-xl bg-marigold-tint p-4 font-medium">{t(lang, "cbDemo")}</p>
          : view ? <p className={`rounded-xl p-4 font-medium ${view.bad ? "bg-red-tint text-[#8f1c13]" : "bg-road-tint text-road-deep"}`}>{t(lang, view.text)}</p>
          : ready && !asking ? <p className="text-soft">{t(lang, "cbReady")}</p> : null}
      </div>
      {waiting && view && <p className="mt-2 text-sm text-soft">{t(lang, "cbWait")} <span className="font-semibold tabular-nums">{clock(view.until - now)}</span></p>}
    </section>
  );
}

/** The helpline to call oneself, and WhatsApp once it is set up on the server. */
export function OtherWays() {
  const [lang] = useLang();
  const [info, setInfo] = useState<CallbackInfo | null>(null);
  useEffect(() => { let live = true; api.callbackInfo().then((i) => { if (live) setInfo(i); }, () => {}); return () => { live = false; }; }, []);
  return (
    <div className="divide-y divide-line rounded-3xl border border-line bg-white">
      <section aria-labelledby="hl-title" className="p-5 md:p-6">
        <h2 id="hl-title" className="flex items-center gap-2.5 text-xl font-bold"><span className="text-road"><Icon name="phone" /></span>{t(lang, "hlTitle")}</h2>
        <p className="mt-1">{t(lang, "hlNote")}</p>
        <a href={`tel:${HELPLINE}`} className="btn btn-quiet mt-4 min-h-12 text-[1.125rem]">{HELPLINE_SHOWN}</a>
      </section>
      <section aria-labelledby="wa-title" className="p-5 md:p-6">
        <h2 id="wa-title" className="flex items-center gap-2.5 text-xl font-bold"><span className="text-road"><Icon name="chat" /></span>{t(lang, "waTitle")}</h2>
        {info?.whatsapp ? (
          <><p className="mt-1">{t(lang, "waNote")}</p>
            <a href={`https://wa.me/${info.whatsapp.slice(1)}`} target="_blank" rel="noreferrer" className="btn btn-quiet mt-4 min-h-12">{t(lang, "waOpen")}</a></>
        ) : <p className="mt-1 text-soft">{t(lang, "waOff")}</p>}
      </section>
    </div>
  );
}
