import { BrowserRouter, Link, Navigate, Route, Routes } from "react-router-dom";
import { Admin } from "./routes/admin/Admin";
import { Chat } from "./routes/citizen/Chat";
import { Track } from "./routes/citizen/Track";

export default function App() {
  return (
    <BrowserRouter>
      <nav className="flex gap-4 bg-slate-800 px-4 py-2 text-sm text-white">
        <span className="font-semibold">Nyaya Setu</span>
        <Link to="/citizen">Citizen</Link><Link to="/track">Track</Link><Link to="/admin">Officer</Link>
      </nav>
      <Routes>
        <Route path="/citizen" element={<Chat />} />
        <Route path="/track" element={<Track />} />
        <Route path="/admin" element={<Admin />} />
        <Route path="*" element={<Navigate to="/citizen" replace />} />
      </Routes>
    </BrowserRouter>
  );
}
