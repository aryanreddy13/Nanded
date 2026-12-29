import { useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import type { Lang } from "../../api/client";
import { useLang } from "../../i18n/useLang";
import { AuthSplit } from "./AuthSplit";
import { PortalShell } from "./PortalShell";

const COPY: Record<Lang, {
  crumbGroup: string;
  crumbPage: string;
  title: string;
  originQuestion: string;
  indian: string;
  nri: string;
  mobileLabel: string;
  mobilePlaceholder: string;
  submit: string;
  backLogin: string;
  errPhone: string;
  demoNote: string;
  doneTitle: string;
  doneBody: string;
  goPost: string;
  goTrack: string;
}> = {
  en: {
    crumbGroup: "Citizens",
    crumbPage: "Verification",
    title: "Verification",
    originQuestion: "Whether you are a citizen of INDIA or an NRI?",
    indian: "Indian",
    nri: "NRI",
    mobileLabel: "Mobile Number",
    mobilePlaceholder: "Please Enter Mobile Number",
    submit: "Submit",
    backLogin: "Already registered? Citizen Login",
    errPhone: "Please enter a valid 10-digit Indian mobile number.",
    demoNote: "Preview UI: SMS OTP verification will connect when backend citizen registration is enabled. You can still submit complaints directly via Post Grievance.",
    doneTitle: "Verification Preview Complete",
    doneBody: "Mobile format verified. Continue directly to Post Grievance or return to Citizen Login.",
    goPost: "Post Grievance",
    goTrack: "Track Grievance",
  },
  hi: {
    crumbGroup: "नागरिक",
    crumbPage: "सत्यापन",
    title: "सत्यापन",
    originQuestion: "क्या आप भारत के नागरिक हैं या NRI?",
    indian: "भारतीय",
    nri: "NRI",
    mobileLabel: "मोबाइल नंबर",
    mobilePlaceholder: "कृपया मोबाइल नंबर दर्ज करें",
    submit: "सबमिट",
    backLogin: "पहले से पंजीकृत हैं? नागरिक लॉगिन",
    errPhone: "कृपया सही 10 अंकों का भारतीय मोबाइल नंबर दर्ज करें।",
    demoNote: "प्रीव्यू UI: SMS OTP सत्यापन बैकएंड नागरिक पंजीकरण सक्रिय होने पर जुड़ेगा। आप सीधे शिकायत दर्ज कर सकते हैं।",
    doneTitle: "सत्यापन प्रीव्यू पूर्ण",
    doneBody: "मोबाइल नंबर फ़ॉर्मेट जाँचा गया। शिकायत दर्ज करने या लॉगिन करने के लिए आगे बढ़ें।",
    goPost: "शिकायत दर्ज करें",
    goTrack: "स्थिति देखें",
  },
  mr: {
    crumbGroup: "नागरिक",
    crumbPage: "पडताळणी",
    title: "पडताळणी",
    originQuestion: "तुम्ही भारताचे नागरिक आहात की NRI?",
    indian: "भारतीय",
    nri: "NRI",
    mobileLabel: "मोबाइल क्रमांक",
    mobilePlaceholder: "कृपया मोबाइल क्रमांक टाका",
    submit: "सबमिट",
    backLogin: "आधीच नोंदणी झाली आहे? नागरिक लॉगिन",
    errPhone: "कृपया वैध 10 अंकी भारतीय मोबाइल क्रमांक टाका.",
    demoNote: "प्रीव्यू UI: बॅकएंड नागरिक नोंदणी सुरू झाल्यावर SMS OTP पडताळणी जोडली जाईल. सध्या तुम्ही थेट तक्रार नोंदवू शकता.",
    doneTitle: "पडताळणी प्रीव्यू पूर्ण",
    doneBody: "मोबाइल क्रमांकाचे स्वरूप तपासले गेले. तक्रार नोंदवण्यासाठी किंवा लॉगिनसाठी पुढे जा.",
    goPost: "तक्रार नोंदवा",
    goTrack: "स्थिती पहा",
  },
};

export function CitizenVerify() {
  const [lang] = useLang();
  const c = COPY[lang];
  const [origin, setOrigin] = useState<"indian" | "nri">("indian");
  const [mobile, setMobile] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);

  function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const digits = mobile.replace(/\D/g, "");
    const valid = origin === "indian" ? digits.length === 10 : digits.length >= 7 && digits.length <= 15;
    if (!valid) {
      setError(c.errPhone);
      return;
    }
    setError(null);
    setDone(true);
  }

  return (
    <PortalShell active="register" breadcrumbs={[{ label: c.crumbGroup }, { label: c.crumbPage }]}>
      <AuthSplit>
        <div className="ns-auth-card">
          <h1 className="text-[28px] font-medium tracking-tight text-[#5e4082] sm:text-[32px]">
            {c.title}
          </h1>

          {done ? (
            <div className="mt-6 space-y-4">
              <div role="status" className="rounded-lg border border-[#bbf7d0] bg-[#f0fdf4] p-4 text-sm text-[#166534]">
                <div className="font-bold">{c.doneTitle}</div>
                <p className="mt-1">{c.doneBody}</p>
              </div>
              <div className="flex flex-wrap gap-2">
                <Link to="/citizen" className="ns-btn-terra">{c.goPost}</Link>
                <Link to="/track" className="ns-btn-slate">{c.goTrack}</Link>
                <Link to="/login" className="ns-btn-outline">{c.backLogin}</Link>
              </div>
            </div>
          ) : (
            <form onSubmit={handleSubmit} className="mt-6 space-y-5" noValidate>
              <fieldset>
                <legend className="text-[14.5px] font-semibold text-[#1f2937]">
                  {c.originQuestion} <span className="text-[#d2573d]">*</span>
                </legend>
                <div className="mt-2.5 flex items-center gap-7 text-sm font-medium text-[#374151]">
                  <label className="inline-flex cursor-pointer items-center gap-2">
                    <input
                      type="radio"
                      name="citizen-origin"
                      checked={origin === "indian"}
                      onChange={() => setOrigin("indian")}
                      className="h-4 w-4 accent-[#1d4ed8]"
                    />
                    {c.indian}
                  </label>
                  <label className="inline-flex cursor-pointer items-center gap-2">
                    <input
                      type="radio"
                      name="citizen-origin"
                      checked={origin === "nri"}
                      onChange={() => setOrigin("nri")}
                      className="h-4 w-4 accent-[#1d4ed8]"
                    />
                    {c.nri}
                  </label>
                </div>
              </fieldset>

              <div>
                <label htmlFor="verify-mobile" className="block text-[14.5px] font-semibold text-[#1f2937]">
                  {c.mobileLabel} <span className="text-[#d2573d]">*</span>
                </label>
                <input
                  id="verify-mobile"
                  type="tel"
                  className="ns-auth-input mt-1.5"
                  value={mobile}
                  onChange={(e) => setMobile(e.target.value)}
                  placeholder={c.mobilePlaceholder}
                  autoComplete="tel"
                  required
                />
              </div>

              {error && (
                <p role="alert" className="rounded border border-[#fecaca] bg-[#fef2f2] px-3 py-2 text-sm font-medium text-[#991b1b]">
                  {error}
                </p>
              )}

              <div className="flex flex-wrap items-center gap-4 pt-1">
                <button type="submit" className="ns-btn-terra">{c.submit}</button>
                <Link to="/login" className="text-sm font-semibold text-[#5e4082] hover:underline">
                  {c.backLogin}
                </Link>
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
