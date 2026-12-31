import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, api, type Account } from "../../api/client";
import { Mark } from "../../components/Bridge";
import { LangPicker } from "../../components/LangPicker";
import { staffText } from "../../i18n/staff";
import { useLang } from "../../i18n/useLang";

/** Department login: one account for each department and one for the supervisor. Plain links, because the console also opens on its own. */
export function Login({ notice }: { notice: string | null }) {
  const [lang] = useLang();
  const say = (text: string) => staffText(lang, text);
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
    <div lang={lang} className="min-h-dvh">
      <header className="sticky top-0 z-30 border-b border-line bg-white">
        <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-5 sm:gap-5 md:px-8">
          <a href="/" className="flex items-center gap-2.5 text-[1.125rem] leading-none font-bold whitespace-nowrap text-road-deep sm:text-[1.375rem]"><Mark /><span className="max-[359px]:sr-only">Nyaya Setu</span></a>
          <LangPicker />
        </div>
      </header>
      <main>
        <div className="page-top"><div className="mx-auto max-w-md px-5 pt-10 pb-10 md:pt-14">
        <h1 className="display text-[clamp(2.25rem,6vw,3rem)]">{say("Department login")}</h1>
        <p className="mt-3">{say("Enter the login ID of your department and its password.")}</p>
        </div></div>
        <div className="mx-auto max-w-md px-5 pb-12">
        {notice && <p role="status" className="mt-6 rounded-xl bg-marigold-tint p-4 font-medium">{notice}</p>}
        {missing && (
          <div role="alert" className="mt-6 rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">
            <p>{say("The list of departments could not be loaded.")}</p>
            <button type="button" onClick={load} className="btn btn-quiet btn-sm mt-3">{say("Try again")}</button>
          </div>
        )}
        <form onSubmit={(e) => void submit(e)} className="mt-7 space-y-5">
          <div>
            <label className="block font-medium">{say("Login ID")}
              <input className="field mt-1.5 uppercase placeholder:normal-case" value={typed} onChange={(e) => setTyped(e.target.value)} placeholder={say("For example D002")} autoComplete="username" autoCapitalize="characters" spellCheck={false} aria-describedby="login-name" required />
            </label>
            <p id="login-name" aria-live="polite" className="mt-1.5 min-h-6 font-medium text-road-deep">{account?.name}</p>
          </div>
          <label className="block font-medium">{say("Password")}
            <input className="field mt-1.5" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{say(error)}</p>}
          <button type="submit" disabled={busy || !accounts} className="btn btn-act min-h-14 w-full text-[1.125rem]">{say(busy ? "Logging in…" : "Log in")}</button>
        </form>
        </div>
      </main>
    </div>
  );
}
