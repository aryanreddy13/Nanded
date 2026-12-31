import { lazy, Suspense } from "react";
import { BrowserRouter, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { SafePart } from "./components/SafePart";
import { RequireCitizen } from "./components/RequireCitizen";
import { Chat } from "./routes/citizen/Chat";
import { Journey } from "./routes/citizen/Journey";
import { MissedCall } from "./routes/citizen/MissedCall";
import { SevakAI } from "./routes/citizen/SevakAI";
import { Track } from "./routes/citizen/Track";
import { CitizenLogin } from "./routes/home/CitizenLogin";
import { Home } from "./routes/home/Home";
import { SiteShell } from "./routes/home/SiteShell";

// citizens on phones should not download the officer console and its map
const Admin = lazy(() => import("./routes/admin/Admin").then((m) => ({ default: m.Admin })));

function CitizenRegister() {
  const st = useLocation().state as { carryText?: string } | null;
  return <Chat intro={<Journey />} initialText={st?.carryText} />;
}

export default function App() {
  return (
    <BrowserRouter>
      <SafePart><Routes>
        <Route path="/" element={<Home />} />
        <Route path="/login" element={<CitizenLogin />} />
        <Route path="/citizen" element={<RequireCitizen><SiteShell><CitizenRegister /></SiteShell></RequireCitizen>} />
        <Route path="/track" element={<RequireCitizen><SiteShell><Track /></SiteShell></RequireCitizen>} />
        <Route path="/call" element={<RequireCitizen><SiteShell><MissedCall /></SiteShell></RequireCitizen>} />
        <Route path="/sevak" element={<SiteShell assistant={false}><SevakAI /></SiteShell>} />
        <Route path="/admin" element={<Suspense fallback={null}><Admin /></Suspense>} />
        <Route path="/register" element={<Navigate to="/login" replace />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes></SafePart>
    </BrowserRouter>
  );
}
