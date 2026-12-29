import { useEffect, useState, type FormEvent } from "react";
import { ApiError, api, type Lang } from "../../api/client";
import { useLang } from "../../i18n/useLang";
import { AuthSplit } from "../home/AuthSplit";
import { PortalLogoLockup } from "../home/PortalLogo";
import "../home/home.css";

const COPY: Record<Lang, {
  portalTitle: string;
  portalSub: string;
  helpline: string;
  homeLink: string;
  crumb: string;
  eyebrow: string;
  heading: string;
  sub: string;
  idLabel: string;
  idPlaceholder: string;
  passLabel: string;
  passPlaceholder: string;
  loginBtn: string;
  loggingIn: string;
  forgotBtn: string;
  forgotInfo: string;
  domainLabel: string;
  hintDistrict: string;
  hintCollege: string;
  securityNote: string;
}> = {
  en: {
    portalTitle: "GRIEVANCE REDRESSAL PORTAL",
    portalSub: "Nyaya Setu · Nanded District",
    helpline: "Official Staff Portal · Nanded District",
    homeLink: "Home",
    crumb: "Officer Login",
    eyebrow: "Authorized Access Only",
    heading: "Officer Login",
    sub: "Sign in with your assigned department ID to review, assign, and resolve citizen grievances.",
    idLabel: "Officer ID",
    idPlaceholder: "e.g. D001-O1",
    passLabel: "Password",
    passPlaceholder: "Enter your password",
    loginBtn: "Log in",
    loggingIn: "Signing in…",
    forgotBtn: "Forgot password?",
    forgotInfo: "Officer credentials are issued and reset by the district administrator using app.set_password.",
    domainLabel: "Active domain",
    hintDistrict: "Use a District ID (e.g. D001-O1).",
    hintCollege: "Use a College ID (e.g. D101-O1).",
    securityNote: "All sign-in attempts and administrative actions are recorded in the SHA-256 audit ledger.",
  },
  hi: {
    portalTitle: "लोक शिकायत निवारण पोर्टल",
    portalSub: "न्याय सेतु · नांदेड़ जिला",
    helpline: "अधिकृत अधिकारी पोर्टल · नांदेड़ जिला",
    homeLink: "होम",
    crumb: "अधिकारी लॉगिन",
    eyebrow: "केवल अधिकृत उपयोग",
    heading: "अधिकारी लॉगिन",
    sub: "शिकायतों की समीक्षा, आवंटन और समाधान के लिए अपनी विभागीय आईडी से लॉगिन करें।",
    idLabel: "Officer ID",
    idPlaceholder: "जैसे D001-O1",
    passLabel: "Password",
    passPlaceholder: "अपना पासवर्ड दर्ज करें",
    loginBtn: "Log in",
    loggingIn: "लॉगिन हो रहा है…",
    forgotBtn: "पासवर्ड भूल गए?",
    forgotInfo: "अधिकारी पासवर्ड जिला प्रशासक द्वारा app.set_password से जारी व रीसेट किए जाते हैं।",
    domainLabel: "सक्रिय डोमेन",
    hintDistrict: "डिस्ट्रिक्ट आईडी उपयोग करें (जैसे D001-O1)।",
    hintCollege: "कॉलेज आईडी उपयोग करें (जैसे D101-O1)।",
    securityNote: "सभी लॉगिन प्रयास और प्रशासनिक कार्य SHA-256 ऑडिट लेजर में दर्ज होते हैं।",
  },
  mr: {
    portalTitle: "तक्रार निवारण पोर्टल",
    portalSub: "न्याय सेतू · नांदेड जिल्हा",
    heading: "अधिकारी लॉगिन",
    helpline: "अधिकृत अधिकारी पोर्टल · नांदेड जिल्हा",
    homeLink: "मुख्यपृष्ठ",
    crumb: "अधिकारी लॉगिन",
    eyebrow: "केवळ अधिकृत प्रवेश",
    sub: "तक्रारींची तपासणी, वाटप आणि निवारणासाठी तुमच्या विभागीय आयडीने लॉगिन करा.",
    idLabel: "Officer ID",
    idPlaceholder: "उदा. D001-O1",
    passLabel: "Password",
    passPlaceholder: "तुमचा पासवर्ड टाका",
    loginBtn: "Log in",
    loggingIn: "लॉगिन होत आहे…",
    forgotBtn: "पासवर्ड विसरलात?",
    forgotInfo: "अधिकारी पासवर्ड जिल्हा प्रशासकाद्वारे app.set_password ने जारी व रीसेट केले जातात.",
    domainLabel: "सक्रिय डोमेन",
    hintDistrict: "जिल्हा आयडी वापरा (उदा. D001-O1).",
    hintCollege: "महाविद्यालय आयडी वापरा (उदा. D101-O1).",
    securityNote: "सर्व लॉगिन प्रयत्न आणि प्रशासकीय कृती SHA-256 ऑडिट लेजरमध्ये नोंदवल्या जातात.",
  },
};

export function Login({ notice }: { notice: string | null }) {
  const [lang, setLang] = useLang();
  const c = COPY[lang];
  const [officer, setOfficer] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [forgotOpen, setForgotOpen] = useState(false);
  const [domain, setDomain] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    api.health().then((h) => { if (alive) setDomain(h.domain); }).catch(() => {});
    return () => { alive = false; };
  }, []);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(officer.trim(), password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "could not reach the server");
      setBusy(false);
    }
  }

  return (
    <div lang={lang} className="ns-portal flex min-h-dvh flex-col bg-white">
      {/* Slim official utility strip — keeps continuity with every other page */}
      <div className="ns-utility">
        <div className="ns-container flex min-h-9 flex-wrap items-center justify-between gap-2 py-1.5">
          <span className="font-medium text-white/95">{c.helpline}</span>
          <div className="inline-flex items-center gap-1" role="group" aria-label="Language">
            {(["en", "mr", "hi"] as Lang[]).map((code) => (
              <button
                key={code}
                type="button"
                className="ns-utility-btn"
                aria-pressed={lang === code}
                onClick={() => setLang(code)}
              >
                {code === "en" ? "English" : code === "mr" ? "मराठी" : "हिंदी"}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Clean official brand header (plain anchors so Login works standalone in tests) */}
      <header className="border-b border-[#e5e7eb] bg-white">
        <div className="ns-container flex flex-wrap items-center justify-between gap-4 py-3">
          <a href="/" className="no-underline">
            <PortalLogoLockup title={c.portalTitle} subtitle={c.portalSub} />
          </a>
          <nav aria-label="Officer login links" className="flex items-center gap-5 text-sm font-semibold text-[#374151]">
            <a href="/" className="hover:text-[#56306e] hover:underline">{c.homeLink}</a>
            <a href="/citizen" className="hover:text-[#56306e] hover:underline">Post Grievance</a>
            <a href="/track" className="hover:text-[#56306e] hover:underline">Track</a>
          </nav>
        </div>
      </header>

      {/* Matching gradient breadcrumb strip */}
      <div className="ns-breadcrumb">
        <div className="ns-container flex items-center gap-2 py-2.5 text-sm">
          <a href="/" className="text-white hover:underline">{c.homeLink}</a>
          <span aria-hidden="true" className="opacity-80">›</span>
          <span className="font-semibold text-white">{c.crumb}</span>
        </div>
      </div>

      {/* Main crisp flat split workspace */}
      <main className="flex-1">
        <AuthSplit>
          <div className="ns-officer-form">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold uppercase tracking-wider text-[#56306e]">
                {c.eyebrow}
              </span>
              {domain && (
                <span className="inline-flex items-center gap-1.5 rounded border border-[#d6cde0] bg-[#f6f2fa] px-2.5 py-0.5 text-xs font-semibold capitalize text-[#4a2662]">
                  <span className="h-1.5 w-1.5 rounded-full bg-[#56306e]" />
                  {c.domainLabel}: {domain}
                </span>
              )}
            </div>

            <h1 className="mt-2 text-[28px] font-bold tracking-tight text-[#111827]">
              {c.heading}
            </h1>
            <p className="mt-1.5 text-sm leading-relaxed text-[#4b5563]">
              {c.sub}
            </p>

            {notice && (
              <p role="status" className="mt-5 rounded border border-[#f5d08a] bg-[#fffaf0] px-3.5 py-2.5 text-sm text-[#8a4b08]">
                {notice}
              </p>
            )}

            <form onSubmit={(e) => void submit(e)} className="mt-6 space-y-5">
              <div>
                <div className="flex items-center gap-1 text-sm font-semibold text-[#1f2937]">
                  <label htmlFor="officer-id">{c.idLabel}</label>
                  <span aria-hidden="true" className="text-[#c43e2b]">*</span>
                </div>
                <input
                  id="officer-id"
                  className="ns-auth-input mt-1.5"
                  value={officer}
                  onChange={(e) => setOfficer(e.target.value)}
                  placeholder={domain === "college" ? "e.g. D101-O1" : c.idPlaceholder}
                  autoComplete="username"
                  autoCapitalize="characters"
                  required
                />
                {domain && (
                  <p className="mt-1.5 text-xs text-[#6b7280]">
                    {domain === "college" ? c.hintCollege : c.hintDistrict}
                  </p>
                )}
              </div>

              <div>
                <div className="flex items-center gap-1 text-sm font-semibold text-[#1f2937]">
                  <label htmlFor="officer-password">{c.passLabel}</label>
                  <span aria-hidden="true" className="text-[#c43e2b]">*</span>
                </div>
                <input
                  id="officer-password"
                  className="ns-auth-input mt-1.5"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={c.passPlaceholder}
                  autoComplete="current-password"
                  required
                />
              </div>

              {error && (
                <p role="alert" className="rounded border border-[#f1b8b4] bg-[#fef2f2] px-3.5 py-2.5 text-sm font-medium text-[#991b1b]">
                  {error}
                </p>
              )}

              {forgotOpen && (
                <p role="status" className="rounded border border-[#d1d5db] bg-[#f9fafb] px-3.5 py-2.5 text-xs leading-relaxed text-[#374151]">
                  {c.forgotInfo}
                </p>
              )}

              <div className="flex flex-wrap items-center justify-between gap-3 pt-1">
                <button
                  type="submit"
                  disabled={busy}
                  className="ns-btn-plum min-w-[118px]"
                >
                  {busy ? c.loggingIn : c.loginBtn}
                </button>
                <button
                  type="button"
                  onClick={() => setForgotOpen((v) => !v)}
                  className="text-sm font-semibold text-[#374151] underline underline-offset-4 hover:text-[#111827]"
                >
                  {c.forgotBtn}
                </button>
              </div>
            </form>

            <p className="mt-7 border-t border-[#e5e7eb] pt-4 text-xs leading-relaxed text-[#6b7280]">
              {c.securityNote}
            </p>
          </div>
        </AuthSplit>
      </main>
    </div>
  );
}
