import { useEffect, useState, type FormEvent } from "react";
import { Navigate, useLocation, useSearchParams } from "react-router-dom";
import { ApiError, api } from "../../api/client";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { useCitizen } from "../../utils/useCitizen";
import { EmergencyLine } from "./Home";
import { SiteShell } from "./SiteShell";

const PLACES = ["/", "/citizen", "/track", "/call"]; // the only pages a login leads back to
const AGAIN_S = 30;
const WHY: Record<number, Key> = { 401: "loginBadCode", 403: "loginTrial", 410: "loginExpired", 422: "errPhone", 429: "loginTooMany" };
const digits = (s: string) => s.replace(/[०-९]/g, (d) => String(d.charCodeAt(0) - 0x966)).replace(/\D/g, "");
/** Ten digits of an Indian mobile number, or null. */
export function indianMobile(typed: string): string | null {
  const d = digits(typed).replace(/^(?:91|0)(?=\d{10}$)/, "");
  return /^[6-9]\d{9}$/.test(d) ? d : null;
}

/** Two short steps: a phone number, then the code sent to it. */
export function CitizenLogin() {
  const [lang] = useLang();
  const me = useCitizen();
  const from = useLocation().state;
  const wanted = useSearchParams()[0].get("next") ?? "";
  const [setup, setSetup] = useState<{ enabled: boolean; demo?: boolean } | null>(null);
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [enter, setEnter] = useState(false); // the code was sent; now it is typed in
  const [wait, setWait] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<{ key: Key; detail?: string } | null>(null);

  useEffect(() => {
    let live = true;
    api.citizenConfig().then((c) => { if (live) setSetup(c); }, () => { if (live) setError({ key: "errNetwork" }); });
    return () => { live = false; };
  }, []);
  useEffect(() => {
    if (wait <= 0) return;
    const timer = setTimeout(() => setWait(wait - 1), 1000);
    return () => clearTimeout(timer);
  }, [wait]);

  if (me) return <Navigate to={PLACES.includes(wanted) ? wanted : "/citizen"} state={from} replace />;

  async function run(step: () => Promise<void>) {
    setBusy(true); setError(null);
    try { await step(); } catch (e) {
      const code = e instanceof ApiError ? (e.detail as { twilio_code?: number } | null)?.twilio_code : undefined;
      if (!(e instanceof ApiError)) setError({ key: "errNetwork" });
      else if (WHY[e.status]) setError({ key: WHY[e.status] });
      else setError({ key: "loginLater", detail: code ? `Twilio ${code}` : undefined }); // tells whoever set it up what to fix
    } finally { setBusy(false); }
  }

  const send = () => run(async () => {
    const number = indianMobile(phone);
    if (!number) { setError({ key: "errPhone" }); return; }
    await api.citizenCode(number);
    setCode("");
    setEnter(true);
    setWait(AGAIN_S);
  });

  const verify = () => run(() => api.citizenLogin(indianMobile(phone)!, digits(code)));

  const submit = (e: FormEvent) => { e.preventDefault(); void (enter ? verify() : send()); };

  return (
    <SiteShell>
      <main>
        <div className="page-top"><div className="mx-auto max-w-md px-5 pt-10 pb-10 md:pt-14">
        <h1 className="display text-[clamp(2.25rem,6vw,3rem)]">{t(lang, enter ? "loginCodeTitle" : "loginTitle")}</h1>
        <p className="mt-3">{enter ? `${t(lang, "loginSentTo")} +91 ${indianMobile(phone)}` : t(lang, "loginSub")}</p>
        </div></div>
        <div className="mx-auto max-w-md px-5 pb-12">
        {setup && !setup.enabled ? (
          <p role="alert" className="mt-6 rounded-xl bg-marigold-tint p-4 font-medium">{t(lang, "loginOff")}</p>
        ) : (
          <form onSubmit={submit} noValidate className="mt-7 space-y-5">
            {enter ? (
              <label className="block font-medium">{t(lang, "loginCode")}
                <input key="code" autoFocus className="field mt-1.5 min-h-14 text-[1.5rem] font-semibold tracking-[0.3em]" inputMode="numeric" autoComplete="one-time-code" maxLength={10} value={code} onChange={(e) => setCode(e.target.value)} />
              </label>
            ) : (
              <label className="block font-medium">{t(lang, "loginPhone")}
                <span className="mt-1.5 flex items-center gap-2.5">
                  <span className="text-[1.25rem] font-semibold" aria-hidden="true">+91</span>
                  <input key="phone" autoFocus className="field min-h-14 text-[1.25rem] font-semibold" type="tel" inputMode="tel" autoComplete="tel-national" maxLength={16} value={phone} onChange={(e) => setPhone(e.target.value)} />
                </span>
              </label>
            )}
            {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{t(lang, error.key)}{error.detail && <span className="mt-1 block text-xs font-normal">{error.detail}</span>}</p>}
            <button type="submit" className="btn btn-primary min-h-14 w-full text-[1.125rem]" disabled={busy || !setup || (enter ? digits(code).length < 4 : !phone.trim())}>
              {t(lang, busy ? "loginWait" : enter ? "loginVerify" : "loginSend")}
            </button>
            {enter && (
              <div className="flex flex-wrap justify-between gap-3">
                <button type="button" className="link" disabled={busy} onClick={() => { setEnter(false); setError(null); }}>{t(lang, "loginChange")}</button>
                {wait > 0 ? <span className="text-soft">{t(lang, "loginAgain")} ({wait})</span>
                  : <button type="button" className="link" disabled={busy} onClick={() => void send()}>{t(lang, "loginAgain")}</button>}
              </div>
            )}
          </form>
        )}
        {setup?.demo && (
          <button type="button" disabled={busy} onClick={() => void run(api.citizenDemo)} className="btn btn-quiet mt-4 min-h-12 w-full">{t(lang, "loginDemo")}</button>
        )}
        <p className="mt-6 text-sm text-soft">{t(lang, "loginPrivacy")}</p>
        <div className="mt-8"><EmergencyLine /></div>
        </div>
      </main>
    </SiteShell>
  );
}
