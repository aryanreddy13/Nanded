import { useState, type FormEvent } from "react";
import { ApiError, api } from "../../api/client";

export function Login({ notice }: { notice: string | null }) {
  const [officer, setOfficer] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true); setError(null);
    try { await api.login(officer.trim(), password); }
    catch (err) { setError(err instanceof ApiError ? err.message : "could not reach the server"); setBusy(false); }
  }

  const field = "mt-1 w-full rounded-lg border border-stone-200 p-2 text-sm focus:border-indigo-500 focus:outline-none";
  return (
    <form onSubmit={(e) => void submit(e)} className="mx-auto mt-10 max-w-sm space-y-3 rounded-xl border border-stone-200 border-t-4 border-t-indigo-900 bg-white p-5 shadow-sm">
      <h2 className="text-lg font-bold text-indigo-950">Officer login</h2>
      {notice && <p role="status" className="rounded-lg border border-amber-300 bg-amber-50 p-2 text-xs text-amber-950">{notice}</p>}
      <label className="block text-xs font-medium text-slate-600">Officer ID
        <input className={field} value={officer} onChange={(e) => setOfficer(e.target.value)} autoComplete="username" required />
      </label>
      <label className="block text-xs font-medium text-slate-600">Password
        <input className={field} type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
      </label>
      {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
      <button type="submit" disabled={busy} className="w-full rounded-lg bg-indigo-900 px-4 py-2 text-sm font-semibold text-white hover:bg-indigo-800 disabled:bg-slate-300">Log in</button>
    </form>
  );
}
