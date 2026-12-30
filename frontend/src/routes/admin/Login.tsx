import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, api, type Account } from "../../api/client";
import { Mark } from "../../components/Bridge";

/** Department login: one account for each department and one for the supervisor. Plain links, because the console also opens on its own. */
export function Login({ notice }: { notice: string | null }) {
  const [accounts, setAccounts] = useState<Account[] | null>(null);
  const [missing, setMissing] = useState(false);
  const [typed, setTyped] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(() => { setMissing(false); api.accounts().then(setAccounts, () => setMissing(true)); }, []);
  useEffect(load, [load]);

  const account = accounts?.find((a) => a.login_id === typed.trim().toUpperCase());

  async function submit(e: FormEvent) {
    e.preventDefault();
    if (!account) return setError("There is no login with this ID.");
    setBusy(true);
    setError(null);
    try {
      await api.login(account.account_id, password);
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
      <main>
        <div className="page-top"><div className="mx-auto max-w-md px-5 pt-10 pb-10 md:pt-14">
        <h1 className="display text-[clamp(2.25rem,6vw,3rem)]">Department login</h1>
        <p className="mt-3">Enter the login ID of your department and its password.</p>
        </div></div>
        <div className="mx-auto max-w-md px-5 pb-12">
        {notice && <p role="status" className="mt-6 rounded-xl bg-marigold-tint p-4 font-medium">{notice}</p>}
        {missing && (
          <div role="alert" className="mt-6 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">
            <p>The list of departments could not be loaded.</p>
            <button type="button" onClick={load} className="btn btn-quiet btn-sm mt-3">Try again</button>
          </div>
        )}
        <form onSubmit={(e) => void submit(e)} className="mt-7 space-y-5">
          <div>
            <label className="block font-medium">Login ID
              <input className="field mt-1.5 uppercase placeholder:normal-case" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder="For example D002" autoComplete="username" autoCapitalize="characters" spellCheck={false} aria-describedby="login-name" required />
            </label>
            <p id="login-name" aria-live="polite" className="mt-1.5 min-h-6 font-medium text-road-deep">{account?.name}</p>
          </div>
          <label className="block font-medium">Password
            <input className="field mt-1.5" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{error}</p>}
          <button type="submit" disabled={busy || !accounts} className="btn btn-primary min-h-14 w-full text-[1.125rem]">{busy ? "Logging in…" : "Log in"}</button>
        </form>
        <p className="mt-6 text-sm text-soft">Forgot the password? Ask your district administrator to reset it.</p>
        </div>
      </main>
    </div>
  );
}
