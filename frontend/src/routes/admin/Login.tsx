import { useState, type FormEvent } from "react";
import { ApiError, api } from "../../api/client";
import { Bridge, Mark } from "../../components/Bridge";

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

  return (
    <main className="grid min-h-dvh grid-rows-[auto_1fr] bg-marigold md:grid-rows-1 md:grid-cols-[1fr_1.1fr]">
      <div className="flex flex-col justify-between">
        <div className="px-6 pt-6 md:px-12 md:pt-10">
          <a href="/citizen" className="flex w-fit items-center gap-2.5 text-[1.375rem] leading-none font-bold"><Mark />Nyaya Setu</a>
          <p className="display mt-10 hidden max-w-[12ch] text-[clamp(2.5rem,4.6vw,4.25rem)] md:block">Every complaint has someone waiting.</p>
        </div>
        <div className="mt-8 hidden md:block"><Bridge /></div>
      </div>
      <div className="flex items-start justify-center rounded-t-3xl bg-white px-6 py-10 md:items-center md:rounded-none">
        <form onSubmit={(e) => void submit(e)} className="w-full max-w-sm space-y-5">
          <h2 className="text-[2rem] leading-tight font-bold">Officer login</h2>
          {notice && <p role="status" className="rounded-xl bg-marigold-tint p-4">{notice}</p>}
          <label className="block font-medium">Officer ID
            <input className="field mt-1" value={officer} onChange={(e) => setOfficer(e.target.value)} autoComplete="username" autoCapitalize="characters" required />
          </label>
          <label className="block font-medium">Password
            <input className="field mt-1" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
          <button type="submit" disabled={busy} className="btn btn-primary min-h-12 w-full">Log in</button>
        </form>
      </div>
    </main>
  );
}
