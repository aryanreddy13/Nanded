import { lazy, Suspense, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { t, type Key } from "./i18n";
import { useLang } from "./i18n/useLang";
import { Chat } from "./routes/citizen/Chat";
import { Journey } from "./routes/citizen/Journey";
import { MissedCall } from "./routes/citizen/MissedCall";
import { SevakAI } from "./routes/citizen/SevakAI";
import { Track } from "./routes/citizen/Track";
import { CitizenLogin } from "./routes/home/CitizenLogin";
import { CitizenVerify } from "./routes/home/CitizenVerify";
import { Home } from "./routes/home/Home";
import { PortalShell } from "./routes/home/PortalShell";

// citizens on phones should not download the officer console and its map
const Admin = lazy(() => import("./routes/admin/Admin").then((m) => ({ default: m.Admin })));

function CitizenRegister() {
  const st = useLocation().state as { carryText?: string } | null;
  return <Chat intro={<Journey />} initialText={st?.carryText} />;
}

function CitizenPage({
  active,
  crumbKey,
  sevakTheme = false,
  showFab = true,
  children,
}: {
  active: "citizen" | "track" | "call" | "sevak";
  crumbKey: Key;
  sevakTheme?: boolean;
  showFab?: boolean;
  children: ReactNode;
}) {
  const [lang] = useLang();
  return (
    <PortalShell active={active} breadcrumbs={[{ label: t(lang, crumbKey) }]} showFab={showFab}>
      <div className={`ns-page-body ${sevakTheme ? "ns-sevak-theme" : ""}`}>
        {children}
      </div>
    </PortalShell>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<Home />} />
        <Route path="/login" element={<CitizenLogin />} />
        <Route path="/register" element={<CitizenVerify />} />
        <Route path="/citizen" element={<CitizenPage active="citizen" crumbKey="navRegister"><CitizenRegister /></CitizenPage>} />
        <Route path="/track" element={<CitizenPage active="track" crumbKey="navTrack"><Track /></CitizenPage>} />
        <Route path="/call" element={<CitizenPage active="call" crumbKey="navCall"><MissedCall /></CitizenPage>} />
        <Route path="/sevak" element={<CitizenPage active="sevak" crumbKey="navSevak" sevakTheme showFab={false}><SevakAI /></CitizenPage>} />
        <Route path="/admin" element={<Suspense fallback={null}><Admin /></Suspense>} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
