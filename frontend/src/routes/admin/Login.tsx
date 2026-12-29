import { useState, type FormEvent } from "react";
import { ApiError, api } from "../../api/client";
import { Mark } from "../../components/Bridge";

/** Officer login. Plain links, because the console also opens on its own. */
export function Login({ notice }: { notice: string | null }) {
  const [officer, setOfficer] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.login(officer.trim(), password);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "could not reach the server");
      setBusy(false);
    }
  }

  return (
    <div className="min-h-dvh">
      <header className="border-b border-line bg-white">
        <div className="mx-auto flex max-w-6xl items-center justify-between gap-5 px-5 py-3 md:px-8">
          <a href="/" className="flex items-center gap-2.5 text-[1.375rem] leading-none font-bold text-road-deep"><Mark />Nyaya Setu</a>
          <a href="/" className="link">Citizen site</a>
        </div>
      </header>
      <main className="mx-auto max-w-md px-5 py-12 md:py-20">
        <h1 className="display text-[clamp(2.25rem,6vw,3rem)]">Officer login</h1>
        <p className="mt-3 text-soft">Use your officer ID, for example D001-O1.</p>
        {notice && <p role="status" className="mt-6 rounded-xl bg-marigold-tint p-4 font-medium">{notice}</p>}
        <form onSubmit={(e) => void submit(e)} className="mt-7 space-y-5">
          <label className="block font-medium">Officer ID
            <input className="field mt-1.5" value={officer} onChange={(e) => setOfficer(e.target.value)} autoComplete="username" autoCapitalize="characters" required />
          </label>
          <label className="block font-medium">Password
            <input className="field mt-1.5" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
          <button type="submit" disabled={busy} className="btn btn-primary min-h-14 w-full text-[1.125rem]">{busy ? "Logging in…" : "Log in"}</button>
        </form>
        <p className="mt-6 text-sm text-soft">Forgot your password? Ask your district administrator to reset it.</p>
      </main>
    </div>
  );
}
