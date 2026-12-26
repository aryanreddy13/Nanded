import { lazy, Suspense } from "react";
import { BrowserRouter, Link, Navigate, NavLink, Route, Routes, useLocation } from "react-router-dom";
import { Mark } from "./components/Bridge";
import { Icon, type IconName } from "./components/Icon";
import { t, type Key } from "./i18n";
import { useLang } from "./i18n/useLang";
import { Chat } from "./routes/citizen/Chat";
import { Journey } from "./routes/citizen/Journey";
import { MissedCall } from "./routes/citizen/MissedCall";
import { SevakAI } from "./routes/citizen/SevakAI";
import { Track } from "./routes/citizen/Track";

// citizens on phones should not download the officer console and its map
const Admin = lazy(() => import("./routes/admin/Admin").then((m) => ({ default: m.Admin })));

const PAGES: { to: string; label: Key; icon: IconName }[] = [
  { to: "/citizen", label: "navRegister", icon: "pen" },
  { to: "/track", label: "navTrack", icon: "search" },
  { to: "/call", label: "navCall", icon: "phone" },
  { to: "/sevak", label: "navSevak", icon: "chat" },
];

function CitizenRegister() {
  const st = useLocation().state as { carryText?: string } | null;
  return <Chat intro={<Journey />} initialText={st?.carryText} />;
}

function SiteMenu() {
  const [lang] = useLang();
  const office = useLocation().pathname.startsWith("/admin");
  if (office) return null; // the officer console has its own menu
  return (
    <>
      <header lang={lang} className="bg-marigold">
        <div className="mx-auto flex max-w-6xl items-center gap-8 px-5 py-3 md:px-8">
          <Link to="/citizen" className="flex items-center gap-2.5 text-[1.375rem] leading-none font-bold">
            <Mark />{t(lang, "brand")}
          </Link>
          <nav className="ml-auto hidden gap-1 md:flex">
            {PAGES.map((p) => (
              <NavLink key={p.to} to={p.to}
                className={({ isActive }) => `rounded-lg px-3.5 py-2 font-semibold ${isActive ? "bg-ink text-white" : "hover:bg-marigold-deep"}`}>
                {t(lang, p.label)}
              </NavLink>
            ))}
          </nav>
          <NavLink to="/admin" className="ml-auto rounded-lg py-2 font-medium underline decoration-1 underline-offset-4 hover:decoration-2 md:ml-0">{t(lang, "navOfficer")}</NavLink>
        </div>
      </header>
      <nav lang={lang} className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-4 border-t border-line bg-white pb-[env(safe-area-inset-bottom)] md:hidden">
        {PAGES.map((p) => (
          <NavLink key={p.to} to={p.to}
            className={({ isActive }) => `flex min-h-16 flex-col items-center justify-center gap-0.5 text-center text-xs font-semibold ${isActive ? "bg-road-tint text-road" : "text-soft"}`}>
            <Icon name={p.icon} />{t(lang, p.label)}
          </NavLink>
        ))}
      </nav>
    </>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <SiteMenu />
      <Routes>
        <Route path="/citizen" element={<CitizenRegister />} />
        <Route path="/track" element={<Track />} />
        <Route path="/call" element={<MissedCall />} />
        <Route path="/sevak" element={<SevakAI />} />
        <Route path="/admin" element={<Suspense fallback={null}><Admin /></Suspense>} />
        <Route path="*" element={<Navigate to="/citizen" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
