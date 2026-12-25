import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { Admin } from "./routes/admin/Admin";
import { Chat } from "./routes/citizen/Chat";
import { MissedCall } from "./routes/citizen/MissedCall";
import { Track } from "./routes/citizen/Track";

export default function App() {
  return (
    <BrowserRouter>
      <nav className="flex items-center justify-between border-b-4 border-amber-500 bg-indigo-950 px-5 py-3 text-sm text-white shadow-sm">
        <div className="flex items-center gap-2">
          <span className="inline-block h-2.5 w-2.5 rounded-full bg-amber-400" />
          <span className="text-base font-bold tracking-tight">Nyaya Setu</span>
        </div>
        <div className="flex items-center gap-4 font-medium">
          <Link className="rounded px-2.5 py-1 hover:bg-indigo-900" to="/citizen">Citizen</Link>
          <Link className="rounded px-2.5 py-1 hover:bg-indigo-900" to="/track">Track</Link>
          <Link className="rounded px-2.5 py-1 hover:bg-indigo-900" to="/call">Missed call</Link>
          <Link className="rounded px-2.5 py-1 hover:bg-indigo-900" to="/admin">Officer</Link>
        </div>
      </nav>
      <Routes>
        <Route path="/citizen" element={<Chat />} />
        <Route path="/track" element={<Track />} />
        <Route path="/call" element={<MissedCall />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="*" element={<Navigate to="/citizen" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
