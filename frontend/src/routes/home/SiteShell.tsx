import { useState, type ReactNode } from "react";
import { Link, NavLink, useLocation } from "react-router-dom";
import { citizen } from "../../api/client";
import { Mark } from "../../components/Bridge";
import { Icon, type IconName } from "../../components/Icon";
import { t, type Key } from "../../i18n";
import { LangPicker } from "../../components/LangPicker";
import { useLang } from "../../i18n/useLang";
import { useCitizen } from "../../utils/useCitizen";
import { SevakPopup } from "./SevakPopup";
import "./sevak.css";

const PAGES: { to: string; label: Key; icon: IconName }[] = [
  { to: "/citizen", label: "navRegister", icon: "pen" },
  { to: "/track", label: "navTrack", icon: "search" },
  { to: "/call", label: "navSeva", icon: "phone" },
];

/** The frame of every citizen page: one header, with the language choice in the top right corner, and the assistant button. */
export function SiteShell({ children, assistant = true }: { children: ReactNode; /** Off only on the page that is the assistant itself. */ assistant?: boolean }) {
  const [lang, setLang] = useLang();
  const me = useCitizen();
  const start = useLocation().pathname === "/"; // departments log in from here only, and nobody switches while logged in
  const [chat, setChat] = useState(false);
  return (
    <div lang={lang} className="ns-portal flex min-h-dvh flex-col">
      {/* The bar with the language choice stays in sight. Log out, or the department login on the first page, sits in it from tablet width on, and in a row below it on a phone, which scrolls away. */}
      <header className="contents">
        <div className="sticky top-0 z-30 border-b border-line bg-white">
          <div className="mx-auto flex h-16 max-w-6xl items-center gap-x-3 px-5 sm:gap-x-5 md:px-8">
            <Link to="/" className="flex items-center gap-2.5 text-[1.125rem] leading-none font-bold whitespace-nowrap text-road-deep sm:text-[1.375rem]"><Mark /><span className="max-[359px]:sr-only">{t(lang, "brand")}</span></Link>
            <nav aria-label={t(lang, "navMenu")} className="hidden gap-1 lg:flex">
              {PAGES.map((p) => (
                <NavLink key={p.to} to={p.to} className={({ isActive }) => `rounded-lg px-3.5 py-2 font-semibold ${isActive ? "bg-road-tint text-road-deep shadow-[inset_0_-3px_0_var(--color-marigold)]" : "hover:bg-ground"}`}>{t(lang, p.label)}</NavLink>
              ))}
            </nav>
            <LangPicker />
          </div>
        </div>
        {(me || start) && <div className="flex items-center justify-end gap-3 border-b border-line bg-white px-5 py-2 sm:fixed sm:top-0 sm:right-[calc(max(0px,(100vw-72rem)/2)+15.75rem)] sm:z-30 sm:h-15 sm:border-0 sm:p-0">
          {me ? <button type="button" onClick={() => citizen.clear()} className="link">{t(lang, "logOut")}</button>
            : <Link to="/admin" className="btn btn-quiet btn-sm">{t(lang, "officerLogin")}</Link>}
        </div>}
      </header>
      <div className="flex-1 pb-20 lg:pb-0">{children}</div>
      <nav aria-label={t(lang, "navMenu")} className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-3 border-t border-line bg-white pb-[env(safe-area-inset-bottom)] lg:hidden">
        {PAGES.map((p) => (
          <NavLink key={p.to} to={p.to} className={({ isActive }) => `flex min-h-16 flex-col items-center justify-center gap-0.5 text-center text-xs font-semibold ${isActive ? "bg-road-tint text-road shadow-[inset_0_3px_0_var(--color-marigold)]" : "text-soft"}`}>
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
