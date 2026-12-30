import { useState, type ReactNode } from "react";
import { Link, NavLink } from "react-router-dom";
import { citizen } from "../../api/client";
import { Mark } from "../../components/Bridge";
import { Icon, type IconName } from "../../components/Icon";
import { LANG_LABELS, t, type Key } from "../../i18n";
import type { Lang } from "../../api/client";
import { useLang } from "../../i18n/useLang";
import { useCitizen } from "../../utils/useCitizen";
import { SevakPopup } from "./SevakPopup";
import "./sevak.css";

const PAGES: { to: string; label: Key; icon: IconName }[] = [
  { to: "/citizen", label: "navRegister", icon: "pen" },
  { to: "/track", label: "navTrack", icon: "search" },
  { to: "/call", label: "navSeva", icon: "phone" },
];

/** The frame of every citizen page: one header, with the officer login at the top right, and the assistant button. */
export function SiteShell({ children, assistant = true, picker = true }: { children: ReactNode; /** Off only on the page that is the assistant itself. */ assistant?: boolean; /** Off where the page has its own language buttons. */ picker?: boolean }) {
  const [lang, setLang] = useLang();
  const me = useCitizen();
  const [chat, setChat] = useState(false);
  return (
    <div lang={lang} className="ns-portal flex min-h-dvh flex-col">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-5 gap-y-2 px-5 py-3 md:px-8">
          <Link to="/" className="flex items-center gap-2.5 text-[1.375rem] leading-none font-bold text-road-deep"><Mark />{t(lang, "brand")}</Link>
          <nav aria-label={t(lang, "navMenu")} className="hidden gap-1 lg:flex">
            {PAGES.map((p) => (
              <NavLink key={p.to} to={p.to} className={({ isActive }) => `rounded-lg px-3.5 py-2 font-semibold ${isActive ? "bg-road-tint text-road-deep" : "hover:bg-ground"}`}>{t(lang, p.label)}</NavLink>
            ))}
          </nav>
          <div className="ml-auto flex items-center gap-3">
            {picker && (<select aria-label={t(lang, "navLanguage")} value={lang} onChange={(e) => setLang(e.target.value as Lang)} className="min-h-10 rounded-lg bg-white font-medium">
              {(Object.keys(LANG_LABELS) as Lang[]).map((l) => <option key={l} value={l}>{LANG_LABELS[l]}</option>)}
            </select>)}
            {me && <button type="button" onClick={() => citizen.clear()} className="link">{t(lang, "logOut")}</button>}
            <Link to="/admin" className="btn btn-quiet btn-sm">{t(lang, "officerLogin")}</Link>
          </div>
        </div>
      </header>
      <div className="flex-1 pb-20 lg:pb-0">{children}</div>
      <nav aria-label={t(lang, "navMenu")} className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-3 border-t border-line bg-white pb-[env(safe-area-inset-bottom)] lg:hidden">
        {PAGES.map((p) => (
          <NavLink key={p.to} to={p.to} className={({ isActive }) => `flex min-h-16 flex-col items-center justify-center gap-0.5 text-center text-xs font-semibold ${isActive ? "bg-road-tint text-road" : "text-soft"}`}>
            <Icon name={p.icon} />{t(lang, p.label)}
          </NavLink>
        ))}
      </nav>
      {assistant && (
        <>
          <SevakPopup open={chat} lang={lang} onLang={setLang} onClose={() => setChat(false)} />
          <button type="button" onClick={() => setChat(!chat)} className="ns-fab-bot" aria-label={t(lang, "openSevak")} aria-expanded={chat}>
            <Icon name={chat ? "close" : "chat"} size={26} />
          </button>
        </>
      )}
    </div>
  );
}
