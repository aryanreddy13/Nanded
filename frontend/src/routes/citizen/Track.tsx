import { useState } from "react";
import { ApiError, api, type GrievanceDetail } from "../../api/client";
import { CasePath } from "../../components/CasePath";
import { LangPicker } from "../../components/LangPicker";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";

const LOCALE = { mr: "mr-IN", hi: "hi-IN", en: "en-IN" } as const;
const ERRORS: Record<number, Key> = { 403: "errProof", 404: "errNotFound", 409: "errState" };

export function Track() {
  const [lang, setLang] = useLang();
  const [id, setId] = useState("");
  const [phone, setPhone] = useState("");
  const [caseCode, setCaseCode] = useState("");
  const [reason, setReason] = useState("");
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [msg, setMsg] = useState<{ key: Key; status: string } | null>(null);
  const [error, setError] = useState<Key | null>(null);

  const status = (s: string) => t(lang, `st_${s}` as Key) ?? s;
  const fail = (e: unknown) => setError(e instanceof ApiError ? ERRORS[e.status] ?? "errGeneric" : "errNetwork");

  async function go() {
    setError(null); setMsg(null); setG(null);
    try {
      setG(await api.grievance(id.trim()));
    } catch (e) { fail(e); }
  }

  // Shield Mode cases store no phone number: the private case code is the only proof of who the citizen is.
  const proof = () => (g?.sensitive ? { case_token: caseCode.trim() || undefined } : { phone: phone.trim() || undefined });

  async function confirmFix() {
    if (!g) return;
    setError(null); setMsg(null);
    try {
      const r = await api.confirmResolution(g.grievance_id, proof());
      await go();
      setMsg({ key: "confirmed", status: r.status });
    } catch (e) { fail(e); }
  }

  async function disputeFix() {
    if (!g) return;
    setError(null); setMsg(null);
    try {
      const r = await api.disputeResolution(g.grievance_id, {
        ...proof(),
        reason: reason.trim() || "Issue not resolved",
      });
      await go();
      setMsg({ key: "disputed", status: r.status });
    } catch (e) { fail(e); }
  }

  return (
    <main lang={lang} className="pb-28 md:pb-16">
      <div className="bg-marigold">
        <form className="mx-auto max-w-6xl px-5 pt-6 pb-10 md:px-8 md:pt-10 md:pb-14" onSubmit={(e) => { e.preventDefault(); if (id.trim()) void go(); }}>
          <LangPicker lang={lang} onPick={setLang} />
          <h1 className="display mt-8 text-[clamp(2.5rem,6vw,4.5rem)]">{t(lang, "track")}</h1>
          <div className="mt-6 flex max-w-xl flex-col gap-3 sm:flex-row">
            <input className="field min-h-14 border-0 text-[1.25rem] font-semibold" aria-label={t(lang, "trackId")} aria-describedby="track-hint" autoCapitalize="characters" value={id} onChange={(e) => setId(e.target.value)} placeholder="NS-000001" />
            <button type="submit" className="btn btn-primary min-h-14 px-8 text-[1.125rem]" disabled={!id.trim()}>{t(lang, "trackBtn")}</button>
          </div>
          <p id="track-hint" className="mt-3">{t(lang, "trackHint")}</p>
        </form>
      </div>
      <div className="mx-auto max-w-6xl px-5 md:px-8">
      {error && <p role="alert" className="mt-6 max-w-xl rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{t(lang, error)}</p>}
      {g && (
        <div className="arrive pt-10">
          <div className="flex flex-wrap items-baseline justify-between gap-x-8 gap-y-1">
            <strong className="display text-[2.5rem]">{g.grievance_id}</strong>
            <span className="text-base font-semibold">
              {status(g.status)}, {t(lang, "due")} {new Date(g.due_at).toLocaleDateString(LOCALE[lang], { day: "numeric", month: "long", year: "numeric" })}
            </span>
          </div>
          <div className="mt-8"><CasePath key={g.grievance_id + g.status} status={g.status} lang={lang} car /></div>
          {msg && <p role="status" className="mt-8 rounded-xl bg-road-tint p-4 font-semibold text-road-deep">{t(lang, msg.key)}: {status(msg.status)}</p>}

          {g.status === "PROVISIONALLY_CLOSED" && (
            <section className="sheet mt-10 p-5 md:p-7">
              <h2 className="text-[1.5rem] leading-tight font-bold">{t(lang, "isFixed")}</h2>
              <div className="mt-4 grid gap-4 md:grid-cols-2">
                {g.sensitive ? (
                  <label className="font-medium">{t(lang, "caseCode")}
                    <input className="field mt-1" autoComplete="off" value={caseCode} onChange={(e) => setCaseCode(e.target.value)} />
                  </label>
                ) : (
                  <label className="font-medium">{t(lang, "trackPhone")}
                    <input className="field mt-1" inputMode="tel" autoComplete="tel" value={phone} onChange={(e) => setPhone(e.target.value)} />
                  </label>
                )}
                <label className="font-medium">{t(lang, "disputeReason")}
                  <input className="field mt-1" value={reason} onChange={(e) => setReason(e.target.value)} />
                </label>
              </div>
              <div className="mt-5 flex flex-wrap gap-3">
                <button type="button" onClick={() => void confirmFix()} className="btn btn-primary">{t(lang, "confirmFix")}</button>
                <button type="button" onClick={() => void disputeFix()} className="btn btn-danger">{t(lang, "disputeFix")}</button>
              </div>
            </section>
          )}

          <div className="mt-12 max-w-2xl">
            {g.history.length > 0 && (
              <section className="border-t border-line py-5">
                <h2 className="text-base font-bold">{t(lang, "history")}</h2>
                <ol className="mt-3 space-y-3">
                  {g.history.map((h, i) => (
                    <li key={i}>
                      <span className="font-semibold">{status(h.to)}</span>
                      {/* Automatic steps show only their result here; officers see how they were decided. */}
                      {h.actor !== "AI_SYSTEM" && <span className="text-soft"> ({t(lang, `actor_${h.actor}` as Key) ?? h.actor})</span>}
                      {/* notes are written in English by the system or an officer */}
                      {lang === "en" && h.actor !== "AI_SYSTEM" && h.note && <div className="text-soft">{h.note}</div>}
                    </li>
                  ))}
                </ol>
              </section>
            )}
          </div>
        </div>
      )}
      </div>
    </main>
  );
}
