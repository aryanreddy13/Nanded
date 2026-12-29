import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import type { Lang } from "../../api/client";
import { useLang } from "../../i18n/useLang";
import { AuthSplit } from "./AuthSplit";
import { PortalShell } from "./PortalShell";

const COPY: Record<Lang, {
  crumb: string;
  title: string;
  userLabel: string;
  userPlaceholder: string;
  passLabel: string;
  passPlaceholder: string;
  login: string;
  forgot: string;
  register: string;
  demoNote: string;
  forgotNote: string;
  errMissing: string;
  successTitle: string;
  successBody: string;
  goPost: string;
  goTrack: string;
  goCall: string;
}> = {
  en: {
    crumb: "Login",
    title: "Citizen Login",
    userLabel: "Username / Email Id / Mobile No",
    userPlaceholder: "Username / Email Id / Mobile No",
    passLabel: "Password",
    passPlaceholder: "Password",
    login: "Login",
    forgot: "Forgot Password?",
    register: "Citizen Registration",
    demoNote: "Preview UI: backend citizen account & OTP authentication will be connected in the next phase. You can already file, track, or call directly without signing in.",
    forgotNote: "Self service password reset will activate with backend citizen accounts. For immediate help, use Post Grievance or Seva Sathi Call.",
    errMissing: "Enter your username, email or mobile number and password.",
    successTitle: "Demo Login Ready",
    successBody: "Citizen authentication is not yet enabled on the backend. Continue directly to register a complaint, track a case, or call Seva Sathi.",
    goPost: "Post Grievance",
    goTrack: "Track Grievance",
    goCall: "Seva Sathi Call",
  },
  hi: {
    crumb: "लॉगिन",
    title: "नागरिक लॉगिन",
    userLabel: "यूज़रनेम / ईमेल / मोबाइल नंबर",
    userPlaceholder: "यूज़रनेम / ईमेल / मोबाइल नंबर",
    passLabel: "पासवर्ड",
    passPlaceholder: "पासवर्ड",
    login: "लॉगिन",
    forgot: "पासवर्ड भूल गए?",
    register: "नागरिक पंजीकरण",
    demoNote: "प्रीव्यू UI: नागरिक खाता व OTP प्रमाणीकरण अगले चरण में बैकएंड से जोड़ा जाएगा। आप बिना लॉगिन के सीधे शिकायत दर्ज या ट्रैक कर सकते हैं।",
    forgotNote: "पासवर्ड रीसेट सुविधा बैकएंड नागरिक खातों के साथ सक्रिय होगी। तत्काल मदद के लिए सेवा साथी कॉल उपयोग करें।",
    errMissing: "कृपया यूज़रनेम/ईमेल/मोबाइल नंबर और पासवर्ड दर्ज करें।",
    successTitle: "डेमो लॉगिन तैयार",
    successBody: "बैकएंड पर नागरिक खाता अभी सक्रिय नहीं है। शिकायत दर्ज करने, ट्रैक करने या कॉल करने के लिए सीधे आगे बढ़ें।",
    goPost: "शिकायत दर्ज करें",
    goTrack: "स्थिति देखें",
    goCall: "सेवा साथी कॉल",
  },
  mr: {
    crumb: "लॉगिन",
    title: "नागरिक लॉगिन",
    userLabel: "वापरकर्ता नाव / ईमेल / मोबाइल क्रमांक",
    userPlaceholder: "वापरकर्ता नाव / ईमेल / मोबाइल क्रमांक",
    passLabel: "पासवर्ड",
    passPlaceholder: "पासवर्ड",
    login: "लॉगिन",
    forgot: "पासवर्ड विसरलात?",
    register: "नागरिक नोंदणी",
    demoNote: "प्रीव्यू UI: नागरिक खाते व OTP पडताळणी पुढील टप्प्यात बॅकएंडला जोडली जाईल. तुम्ही लॉगिनशिवायही थेट तक्रार नोंदवू किंवा तपासू शकता.",
    forgotNote: "पासवर्ड रीसेट बॅकएंड नागरिक खात्यांसह सुरू होईल. त्वरित मदतीसाठी सेवा साथी कॉल वापरा.",
    errMissing: "कृपया वापरकर्ता नाव/ईमेल/मोबाइल आणि पासवर्ड टाका.",
    successTitle: "डेमो लॉगिन तयार",
    successBody: "बॅकएंडवर नागरिक खाते अद्याप सुरू नाही. तक्रार नोंदवण्यासाठी, स्थिती पाहण्यासाठी किंवा कॉलसाठी थेट पुढे जा.",
    goPost: "तक्रार नोंदवा",
    goTrack: "स्थिती पहा",
    goCall: "सेवा साथी कॉल",
  },
};

export function CitizenLogin() {
  const [lang] = useLang();
  const c = COPY[lang];
  const [identity, setIdentity] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [forgotOpen, setForgotOpen] = useState(false);
  const [submitted, setSubmitted] = useState(false);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    if (!identity.trim() || !password.trim()) {
      setError(c.errMissing);
      return;
    }
    setError(null);
    setSubmitted(true);
  }

  return (
    <PortalShell active="login" breadcrumbs={[{ label: c.crumb }]}>
      <AuthSplit>
        <div className="ns-auth-card">
          <h1 className="text-[28px] font-medium tracking-tight text-[#5e4082] sm:text-[32px]">
            {c.title}
          </h1>

          {submitted ? (
            <div className="mt-6 space-y-4">
              <div role="status" className="rounded-lg border border-[#d6e4f2] bg-[#f4f8fc] p-4 text-sm text-[#1e3a5f]">
                <div className="font-bold">{c.successTitle}</div>
                <p className="mt-1">{c.successBody}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link to="/citizen" className="ns-btn-terra">{c.goPost}</Link>
                <Link to="/track" className="ns-btn-slate">{c.goTrack}</Link>
                <Link to="/call" className="ns-btn-outline">{c.goCall}</Link>
              </div>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="mt-6 space-y-5" noValidate>
              <div>
                <label htmlFor="citizen-identity" className="block text-[14.5px] font-semibold text-[#1f2937]">
                  {c.userLabel} <span className="text-[#d2573d]">*</span>
                </label>
                <input
                  id="citizen-identity"
                  className="ns-auth-input mt-1.5"
                  value={identity}
                  onChange={(e) => setIdentity(e.target.value)}
                  placeholder={c.userPlaceholder}
                  autoComplete="username"
                  required
                />
              </div>

              <div>
                <label htmlFor="citizen-password" className="block text-[14.5px] font-semibold text-[#1f2937]">
                  {c.passLabel} <span className="text-[#d2573d]">*</span>
                </label>
                <input
                  id="citizen-password"
                  type="password"
                  className="ns-auth-input mt-1.5"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={c.passPlaceholder}
                  autoComplete="current-password"
                  required
                />
              </div>

              {error && (
                <p role="alert" className="rounded border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-sm font-medium text-[#991b1b]">
                  {error}
                </p>
              )}

              {forgotOpen && (
                <p role="status" className="rounded border border-[#fde68a] bg-[#fffbeb] px-3 py-2 text-xs text-[#92400e]">
                  {c.forgotNote}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-3 pt-1">
                <button type="submit" className="ns-btn-terra">{c.login}</button>
                <button type="button" onClick={() => setForgotOpen((v) => !v)} className="ns-btn-slate">
                  {c.forgot}
                </button>
                <Link to="/register" className="ns-btn-slate">{c.register}</Link>
              </div>

              <p className="border-t border-[#eceef2] pt-4 text-xs leading-relaxed text-[#6b7280]">
                {c.demoNote}
              </p>
            </form>
          )}
        </div>
      </AuthSplit>
    </PortalShell>
  );
}
