import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import type { Lang } from "../../api/client";
import { useLang } from "../../i18n/useLang";
import { PortalLogoLockup } from "./PortalLogo";
import { SevakPopup } from "./SevakPopup";
import "./home.css";

export interface BreadcrumbItem {
  label: string;
  to?: string;
}

export const PORTAL_ICON = {
  post: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8zM14 2v6h6M8 13h8M8 17h5M15 17l3-3 2 2-3 3",
  track: "M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h7M14 2v6h6M16.5 17.5a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM19 20l2.5 2.5",
  remind: "M12 21a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM12 9v4l2.5 2.5M5 3L2 6M22 6l-3-3",
  user: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8z",
  userPlus: "M16 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2M8.5 11a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM20 8v6M23 11h-6",
  briefcase: "M4 7h16a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V9a2 2 0 0 1 2-2zM9 7V5a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2v2",
  phone: "M22 16.9v3a2 2 0 0 1-2.2 2 19.8 19.8 0 0 1-8.6-3.1 19.5 19.5 0 0 1-6-6 19.8 19.8 0 0 1-3.1-8.7A2 2 0 0 1 4.1 2h3a2 2 0 0 1 2 1.7c.1 1 .4 1.9.7 2.8a2 2 0 0 1-.5 2.1L8.1 9.9a16 16 0 0 0 6 6l1.3-1.3a2 2 0 0 1 2.1-.4c.9.3 1.8.6 2.8.7a2 2 0 0 1 1.7 2z",
  bot: "M12 8V4M8 4h8M6 10h12a2 2 0 0 1 2 2v6a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-6a2 2 0 0 1 2-2zM9.5 15h.01M14.5 15h.01",
  book: "M4 19.5A2.5 2.5 0 0 1 6.5 17H20M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2z",
  news: "M4 22h16a2 2 0 0 0 2-2V4a2 2 0 0 0-2-2H8a2 2 0 0 0-2 2v16a2 2 0 0 1-4 0v-9c0-1.1.9-2 2-2h2M10 6h8M10 10h8M10 14h4",
  smartphone: "M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2zM12 18h.01",
  pause: "M10 4v16M14 4v16",
  play: "M6 4l14 8-14 8z",
  menu: "M3 6h18M3 12h18M3 18h18",
  close: "M6 6l12 12M18 6L6 18",
  search: "M11 19a8 8 0 1 0 0-16 8 8 0 0 0 0 16zM21 21l-4.3-4.3",
  arrowRight: "M5 12h14M13 6l6 6-6 6",
  arrowUp: "M12 19V5M5 12l7-7 7 7",
  shield: "M12 3l7 3v6c0 4.5-3 7.8-7 9-4-1.2-7-4.5-7-9V6l7-3z",
  home: "M3 10.5L12 3l9 7.5V20a1 1 0 0 1-1 1h-5.5v-6.5h-5V21H4a1 1 0 0 1-1-1v-9.5z",
};

export function PortalIcon({ path, size = 20 }: { path: string; size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.8}
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
      <path d={path} />
    </svg>
  );
}

const SHELL_COPY: Record<Lang, {
  helpline: string;
  skip: string;
  brandTitle: string;
  brandSub: string;
  registerTop: string;
  citizenLoginTop: string;
  callTop: string;
  officerTop: string;
  trackTop: string;
  navHome: string;
  navAbout: string;
  navDashboard: string;
  navPost: string;
  navTrack: string;
  navHow: string;
  connectApp: string;
  attribution: string;
  copyright: string;
  updated: string;
  fabLabel: string;
  appTitle: string;
  appBody: string;
  close: string;
  footerLinks: { label: string; to: string }[];
}> = {
  en: {
    helpline: "Emergency: 108 Ambulance · 112 Police",
    skip: "Skip to Main Content",
    brandTitle: "GRIEVANCE REDRESSAL PORTAL",
    brandSub: "Nyaya Setu · Nanded District",
    registerTop: "Citizen Registration",
    citizenLoginTop: "Citizen Login",
    callTop: "Seva Sathi Call",
    officerTop: "Officer Login",
    trackTop: "Track Grievance",
    navHome: "Homepage",
    navAbout: "About Us",
    navDashboard: "Dashboard",
    navPost: "Post Grievance",
    navTrack: "Track Status",
    navHow: "How It Works",
    connectApp: "Citizen & Field App",
    attribution: "Nyaya Setu · Agentic Multilingual Grievance Redressal System · Nanded District (HackFusion 4.0)",
    copyright: "© 2026 Nyaya Setu Demo Portal. Public counts exclude personal data and GPS locations.",
    updated: "Page updated on: 29/12/2026",
    fabLabel: "Open Sevak AI Assistant",
    appTitle: "Nyaya Setu Mobile App (Expo Go)",
    appBody: "The companion citizen app provides mobile filing, tracking, camera SOS and Seva Sathi calling over the same backend. Start the mobile server on your computer and scan the QR code in Expo Go on the same Wi-Fi.",
    close: "Close",
    footerLinks: [
      { label: "Home", to: "/" },
      { label: "Post Grievance", to: "/citizen" },
      { label: "Citizen Login", to: "/login" },
      { label: "Citizen Registration", to: "/register" },
      { label: "Track Status", to: "/track" },
      { label: "Seva Sathi Call", to: "/call" },
      { label: "Officer Login", to: "/admin" },
      { label: "How It Works", to: "/#how-it-works" },
    ],
  },
  hi: {
    helpline: "आपातकालीन: 108 एम्बुलेंस · 112 पुलिस",
    skip: "मुख्य सामग्री पर जाएँ",
    brandTitle: "लोक शिकायत निवारण पोर्टल",
    brandSub: "न्याय सेतु · नांदेड़ जिला",
    registerTop: "नागरिक पंजीकरण",
    citizenLoginTop: "नागरिक लॉगिन",
    callTop: "सेवा साथी कॉल",
    officerTop: "अधिकारी लॉगिन",
    trackTop: "स्थिति देखें",
    navHome: "होमपेज",
    navAbout: "हमारे बारे में",
    navDashboard: "डैशबोर्ड",
    navPost: "शिकायत दर्ज करें",
    navTrack: "स्थिति देखें",
    navHow: "कैसे काम करता है",
    connectApp: "नागरिक व फ़ील्ड ऐप",
    attribution: "न्याय सेतु · बहुभाषी शिकायत निवारण प्रणाली · नांदेड़ जिला (HackFusion 4.0)",
    copyright: "© 2026 न्याय सेतु डेमो पोर्टल। सार्वजनिक आँकड़ों में निजी जानकारी या GPS शामिल नहीं है।",
    updated: "पेज अपडेट: 29/12/2026",
    fabLabel: "सेवक AI सहायक खोलें",
    appTitle: "न्याय सेतु मोबाइल ऐप (Expo Go)",
    appBody: "मोबाइल ऐप से आप फ़ोन से शिकायत दर्ज कर सकते हैं, स्थिति देख सकते हैं, SOS भेज सकते हैं और सेवा साथी से बात कर सकते हैं। उसी Wi-Fi पर Expo Go में QR कोड स्कैन करें।",
    close: "बंद करें",
    footerLinks: [
      { label: "होम", to: "/" },
      { label: "शिकायत दर्ज करें", to: "/citizen" },
      { label: "नागरिक लॉगिन", to: "/login" },
      { label: "पंजीकरण", to: "/register" },
      { label: "स्थिति देखें", to: "/track" },
      { label: "सेवा साथी कॉल", to: "/call" },
      { label: "अधिकारी लॉगिन", to: "/admin" },
      { label: "प्रक्रिया", to: "/#how-it-works" },
    ],
  },
  mr: {
    helpline: "आपत्कालीन: 108 रुग्णवाहिका · 112 पोलीस",
    skip: "मुख्य मजकुराकडे जा",
    brandTitle: "तक्रार निवारण पोर्टल",
    brandSub: "न्याय सेतू · नांदेड जिल्हा",
    registerTop: "नागरिक नोंदणी",
    citizenLoginTop: "नागरिक लॉगिन",
    callTop: "सेवा साथी कॉल",
    officerTop: "अधिकारी लॉगिन",
    trackTop: "स्थिती पहा",
    navHome: "मुख्यपृष्ठ",
    navAbout: "आमच्याबद्दल",
    navDashboard: "डॅशबोर्ड",
    navPost: "तक्रार नोंदवा",
    navTrack: "स्थिती पहा",
    navHow: "कार्यपद्धती",
    connectApp: "नागरिक व फिल्ड अ‍ॅप",
    attribution: "न्याय सेतू · बहुभाषिक तक्रार निवारण प्रणाली · नांदेड जिल्हा (HackFusion 4.0)",
    copyright: "© 2026 न्याय सेतू डेमो पोर्टल. सार्वजनिक आकडेवारीत वैयक्तिक माहिती किंवा GPS नाही.",
    updated: "पृष्ठ अद्ययावत: 29/12/2026",
    fabLabel: "सेवक AI सहाय्यक उघडा",
    appTitle: "न्याय सेतू मोबाइल अ‍ॅप (Expo Go)",
    appBody: "सहकारी मोबाइल अ‍ॅपद्वारे नागरिक तक्रार नोंदणी, स्थिती तपासणी, कॅमेरा SOS आणि सेवा साथी कॉल वापरू शकतात. एकाच Wi-Fi वर Expo Go मध्ये QR कोड स्कॅन करा.",
    close: "बंद करा",
    footerLinks: [
      { label: "मुख्यपृष्ठ", to: "/" },
      { label: "तक्रार नोंदवा", to: "/citizen" },
      { label: "नागरिक लॉगिन", to: "/login" },
      { label: "नागरिक नोंदणी", to: "/register" },
      { label: "स्थिती पहा", to: "/track" },
      { label: "सेवा साथी कॉल", to: "/call" },
      { label: "अधिकारी लॉगिन", to: "/admin" },
      { label: "कार्यपद्धती", to: "/#how-it-works" },
    ],
  },
};

export function PortalShell({
  active = "home",
  breadcrumbs,
  chatOpen: controlledChatOpen,
  onChatOpenChange,
  showFab = true,
  children,
}: {
  active?: "home" | "login" | "register" | "call" | "citizen" | "track" | "sevak";
  breadcrumbs?: BreadcrumbItem[];
  chatOpen?: boolean;
  onChatOpenChange?: (open: boolean) => void;
  showFab?: boolean;
  children: ReactNode;
}) {
  const [lang, setLang] = useLang();
  const c = SHELL_COPY[lang];
  const [largeText, setLargeText] = useState(false);
  const [highContrast, setHighContrast] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [localChatOpen, setLocalChatOpen] = useState(false);
  const [appModal, setAppModal] = useState(false);

  const chatOpen = controlledChatOpen !== undefined ? controlledChatOpen : localChatOpen;
  const setChatOpen = onChatOpenChange ?? setLocalChatOpen;

  return (
    <div lang={lang} className={`ns-portal min-h-dvh flex flex-col ${largeText ? "ns-text-lg" : ""} ${highContrast ? "ns-contrast" : ""}`}>
      <a href="#main-content" className="ns-skip">{c.skip}</a>

      {/* Top dark utility bar */}
      <div className="ns-utility">
        <div className="ns-container flex min-h-9 flex-wrap items-center justify-between gap-2 py-1.5">
          <div className="flex flex-wrap items-center gap-3 font-medium">
            <span className="inline-flex items-center gap-1.5">
              <PortalIcon path={PORTAL_ICON.phone} size={14} />
              <span>{c.helpline}</span>
            </span>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <a href="#main-content" className="ns-utility-btn hidden sm:inline-flex">{c.skip}</a>
            <span aria-hidden="true" className="hidden text-white/30 sm:inline">|</span>
            <div className="inline-flex items-center gap-1" role="group" aria-label="Text size">
              <button type="button" className="ns-utility-btn" aria-pressed={!largeText} onClick={() => setLargeText(false)}>A</button>
              <button type="button" className="ns-utility-btn text-sm font-bold" aria-pressed={largeText} onClick={() => setLargeText(true)}>A+</button>
            </div>
            <span aria-hidden="true" className="text-white/30">|</span>
            <button
              type="button"
              className="ns-utility-btn gap-1"
              aria-pressed={highContrast}
              aria-label="Toggle high contrast"
              onClick={() => setHighContrast((v) => !v)}
            >
              <span className="inline-block h-3.5 w-3.5 rounded-full border border-white/80 bg-white" />
              <span className="inline-block h-3.5 w-3.5 rounded-full border border-white/80 bg-black" />
            </button>
            <span aria-hidden="true" className="text-white/30">|</span>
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
      </div>

      {/* Main official header */}
      <header className="ns-header">
        <div className="ns-container flex items-center justify-between gap-4 py-2.5 md:py-3">
          <Link to="/" className="no-underline">
            <PortalLogoLockup title={c.brandTitle} subtitle={c.brandSub} />
          </Link>

          <button
            type="button"
            className="inline-flex h-10 w-10 items-center justify-center rounded-lg border border-[#d1d5db] text-[#1f2937] lg:hidden"
            aria-label="Toggle navigation menu"
            aria-expanded={menuOpen}
            onClick={() => setMenuOpen((v) => !v)}
          >
            <PortalIcon path={menuOpen ? PORTAL_ICON.close : PORTAL_ICON.menu} />
          </button>

          <div className="hidden flex-col items-end gap-1.5 lg:flex">
            <div className="flex flex-wrap items-center justify-end gap-1">
              <Link to="/register" className="ns-top-action">
                <span className="text-[#c06b82]"><PortalIcon path={PORTAL_ICON.userPlus} size={15} /></span>{c.registerTop}
              </Link>
              <Link to="/login" className="ns-top-action">
                <span className="text-[#c06b82]"><PortalIcon path={PORTAL_ICON.user} size={15} /></span>{c.citizenLoginTop}
              </Link>
              <Link to="/admin" className="ns-top-action">
                <span className="text-[#c06b82]"><PortalIcon path={PORTAL_ICON.briefcase} size={15} /></span>{c.officerTop}
              </Link>
              <Link to="/track" className="ns-top-action">
                <span className="text-[#c06b82]"><PortalIcon path={PORTAL_ICON.track} size={15} /></span>{c.trackTop}
              </Link>
              <Link to="/call" className="ns-top-action">
                <span className="text-[#c06b82]"><PortalIcon path={PORTAL_ICON.phone} size={15} /></span>{c.callTop}
              </Link>
            </div>
            <nav aria-label="Portal navigation" className="flex items-center gap-1">
              <Link to="/" className={`ns-nav-link ${active === "home" ? "ns-nav-link-active" : ""}`} aria-current={active === "home" ? "page" : undefined}>{c.navHome}</Link>
              <Link to="/citizen" className={`ns-nav-link ${active === "citizen" ? "ns-nav-link-active" : ""}`}>{c.navPost}</Link>
              <Link to="/track" className={`ns-nav-link ${active === "track" ? "ns-nav-link-active" : ""}`}>{c.navTrack}</Link>
              <Link to="/#how-it-works" className="ns-nav-link">{c.navHow}</Link>
            </nav>
          </div>
        </div>

        {menuOpen && (
          <nav aria-label="Mobile portal navigation" className="border-t border-[#e5e7eb] bg-white px-4 py-3 lg:hidden">
            <div className="grid grid-cols-2 gap-2">
              <Link to="/citizen" className="ns-service-pill justify-center" onClick={() => setMenuOpen(false)}>
                <PortalIcon path={PORTAL_ICON.post} size={16} />{c.registerTop}
              </Link>
              <Link to="/track" className="ns-service-pill justify-center" onClick={() => setMenuOpen(false)}>
                <PortalIcon path={PORTAL_ICON.track} size={16} />{c.trackTop}
              </Link>
              <Link to="/login" className="ns-service-pill justify-center" onClick={() => setMenuOpen(false)}>
                <PortalIcon path={PORTAL_ICON.user} size={16} />{c.citizenLoginTop}
              </Link>
              <Link to="/register" className="ns-service-pill justify-center" onClick={() => setMenuOpen(false)}>
                <PortalIcon path={PORTAL_ICON.userPlus} size={16} />{c.registerTop}
              </Link>
              <Link to="/call" className="ns-service-pill justify-center" onClick={() => setMenuOpen(false)}>
                <PortalIcon path={PORTAL_ICON.phone} size={16} />{c.callTop}
              </Link>
              <Link to="/admin" className="ns-service-pill justify-center" onClick={() => setMenuOpen(false)}>
                <PortalIcon path={PORTAL_ICON.briefcase} size={16} />{c.officerTop}
              </Link>
            </div>
          </nav>
        )}
      </header>

      {/* Gradient breadcrumb bar (matches citizen-login.jpg & citizen-verification.jpg) */}
      {breadcrumbs && breadcrumbs.length > 0 && (
        <div className="ns-breadcrumb">
          <div className="ns-container flex flex-wrap items-center gap-2 py-2.5">
            <Link to="/" className="inline-flex items-center gap-1.5 text-white hover:underline">
              <PortalIcon path={PORTAL_ICON.home} size={15} />
              <span>Home</span>
            </Link>
            {breadcrumbs.map((b, i) => (
              <span key={`${b.label}-${i}`} className="inline-flex items-center gap-2">
                <span aria-hidden="true" className="opacity-80">›</span>
                {b.to ? (
                  <Link to={b.to} className="text-white hover:underline">{b.label}</Link>
                ) : (
                  <span className="font-semibold text-white">{b.label}</span>
                )}
              </span>
            ))}
          </div>
        </div>
      )}

      <main id="main-content" className="flex-1">
        {children}
      </main>

      {/* Official neutral gray footer */}
      <footer className="ns-footer">
        <div className="ns-container py-7 text-center">
          <div className="flex flex-wrap items-center justify-center gap-x-3 gap-y-2 text-xs font-medium sm:text-[13px]">
            {c.footerLinks.map((item, idx) => (
              <span key={item.label} className="inline-flex items-center gap-3">
                {idx > 0 && <span aria-hidden="true" className="text-white/45">|</span>}
                <Link to={item.to} className="hover:underline">{item.label}</Link>
              </span>
            ))}
          </div>

          <div className="mt-5 flex flex-wrap items-center justify-center gap-4 text-base font-medium text-white">
            <span>{c.connectApp}</span>
            <button
              type="button"
              onClick={() => setAppModal(true)}
              aria-label="iOS App info"
              className="inline-flex h-9 w-9 items-center justify-center rounded-full hover:bg-white/15"
            >
              <svg width="24" height="24" viewBox="0 0 24 24" fill="#ffffff" aria-hidden="true">
                <path d="M16.36 12.78c-.02-2.06 1.68-3.05 1.76-3.1-.96-1.4-2.46-1.6-2.99-1.62-1.27-.13-2.49.75-3.13.75-.65 0-1.64-.73-2.7-.71-1.39.02-2.67.81-3.39 2.05-1.45 2.51-.37 6.23 1.04 8.27.69.99 1.51 2.11 2.59 2.07 1.04-.04 1.43-.67 2.69-.67 1.25 0 1.61.67 2.7.65 1.12-.02 1.82-1.01 2.51-2.01.79-1.15 1.12-2.27 1.14-2.33-.02-.01-2.19-.84-2.22-3.35zM14.3 6.72c.57-.69.96-1.66.85-2.62-.83.03-1.83.55-2.42 1.24-.53.61-.99 1.59-.87 2.53.92.07 1.87-.47 2.44-1.15z" />
              </svg>
            </button>
            <button
              type="button"
              onClick={() => setAppModal(true)}
              aria-label="Android App info"
              className="inline-flex h-9 w-9 items-center justify-center rounded-full hover:bg-white/15"
            >
              <svg width="24" height="24" viewBox="0 0 24 24" fill="#a4c639" aria-hidden="true">
                <path d="M17.52 9.4l1.2-2.07a.5.5 0 0 0-.86-.5l-1.22 2.1A7.6 7.6 0 0 0 12 7.8a7.6 7.6 0 0 0-4.64 1.13L6.14 6.83a.5.5 0 1 0-.86.5L6.48 9.4A6.9 6.9 0 0 0 4 14.7V15h16v-.3a6.9 6.9 0 0 0-2.48-5.3zM8.5 13a.85.85 0 1 1 0-1.7.85.85 0 0 1 0 1.7zm7 0a.85.85 0 1 1 0-1.7.85.85 0 0 1 0 1.7zM4 16v3.5A1.5 1.5 0 0 0 5.5 21H7v1.5a1 1 0 0 0 2 0V21h6v1.5a1 1 0 0 0 2 0V21h1.5a1.5 1.5 0 0 0 1.5-1.5V16H4z" />
              </svg>
            </button>
          </div>

          <div className="mx-auto mt-5 max-w-4xl border-t border-white/25 pt-4 text-xs text-white/90">
            <p>{c.attribution}</p>
            <p className="mt-1">{c.copyright}</p>
            <p className="mt-3 inline-flex items-center gap-1.5 text-sm font-bold text-white">
              <PortalIcon path={PORTAL_ICON.news} size={15} />
              <span>{c.updated}</span>
            </p>
          </div>
        </div>
      </footer>

      {/* Scroll-to-top tab */}
      <button
        type="button"
        onClick={() => window.scrollTo({ top: 0, behavior: "smooth" })}
        aria-label="Scroll to top"
        className="ns-scroll-top"
      >
        <PortalIcon path={PORTAL_ICON.arrowUp} size={18} />
      </button>

      {/* Smooth Sevak AI Floating Popup & Morphing Button */}
      {showFab && (
        <>
          <SevakPopup open={chatOpen} lang={lang} onLang={setLang} onClose={() => setChatOpen(false)} />
          <button
            type="button"
            onClick={() => setChatOpen(!chatOpen)}
            className="ns-fab-bot"
            aria-label={c.fabLabel}
            aria-expanded={chatOpen}
            title={c.fabLabel}
          >
            <span className={`ns-fab-icon ${chatOpen ? "is-hidden" : "is-visible"}`}>
              <PortalIcon path={PORTAL_ICON.bot} size={28} />
            </span>
            <span className={`ns-fab-icon ${chatOpen ? "is-visible" : "is-hidden"}`}>
              <PortalIcon path={PORTAL_ICON.close} size={24} />
            </span>
          </button>
        </>
      )}

      {appModal && (
        <div className="ns-modal-backdrop" role="dialog" aria-modal="true" aria-label={c.appTitle} onClick={() => setAppModal(false)}>
          <div className="w-full max-w-lg rounded-2xl bg-white p-6 text-[#1e242b] shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-start justify-between gap-4 border-b border-[#e2e5ea] pb-3">
              <h3 className="text-lg font-bold">{c.appTitle}</h3>
              <button type="button" onClick={() => setAppModal(false)} aria-label={c.close} className="rounded-lg p-1 text-[#4b5563] hover:bg-[#f3f4f6]">
                <PortalIcon path={PORTAL_ICON.close} />
              </button>
            </div>
            <div className="mt-4 space-y-3 text-sm leading-relaxed text-[#374151]">
              <p>{c.appBody}</p>
              <div className="rounded-xl bg-[#f3f4f6] p-3 font-mono text-xs text-[#111827]">
                cd mobile &amp;&amp; npx expo start --lan --clear
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
