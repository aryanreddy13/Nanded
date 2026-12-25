import { useState } from "react";
import { ApiError, api, type GrievanceDetail, type WhyCardData } from "../../api/client";
import { LangPicker } from "../../components/LangPicker";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { WhyCard } from "./WhyCard";

const LOCALE = { mr: "mr-IN", hi: "hi-IN", en: "en-IN" } as const;
const ERRORS: Record<number, Key> = { 403: "errProof", 404: "errNotFound", 409: "errState" };

export function Track() {
  const [lang, setLang] = useLang();
  const [id, setId] = useState("");
  const [phone, setPhone] = useState("");
  const [caseCode, setCaseCode] = useState("");
  const [reason, setReason] = useState("");
  const [g, setG] = useState<GrievanceDetail | null>(null);
  const [why, setWhy] = useState<WhyCardData | null>(null);
  const [msg, setMsg] = useState<{ key: Key; status: string } | null>(null);
  const [error, setError] = useState<Key | null>(null);

  const status = (s: string) => t(lang, `st_${s}` as Key) ?? s;
  const fail = (e: unknown) => setError(e instanceof ApiError ? ERRORS[e.status] ?? "errGeneric" : "errNetwork");

  function pick(l: typeof lang) {
    setLang(l);
    if (g) api.why(g.grievance_id, l).then(setWhy).catch(() => {});
  }

  async function go() {
    setError(null); setMsg(null); setG(null); setWhy(null);
    try {
      const detail = await api.grievance(id.trim());
      setG(detail);
      api.why(detail.grievance_id, lang).then(setWhy).catch(() => {});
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
    <div lang={lang} className="mx-auto max-w-2xl p-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 className="text-lg font-bold text-indigo-950">{t(lang, "track")}</h2>
        <div className="flex gap-1.5"><LangPicker lang={lang} onPick={pick} /></div>
      </div>
      <div className="flex gap-2 rounded-xl border border-stone-200 bg-white p-2 shadow-sm">
        <input className="flex-1 rounded-lg border border-stone-200 p-2 text-sm focus:border-indigo-500 focus:outline-none" aria-label={t(lang, "trackId")} value={id} onChange={(e) => setId(e.target.value)} placeholder="NS-000001" />
        <button className="rounded-lg bg-indigo-900 px-4 text-sm font-semibold text-white hover:bg-indigo-800 disabled:bg-slate-300" onClick={go} disabled={!id.trim()}>{t(lang, "trackBtn")}</button>
      </div>
      {g && (
        <div className="mt-4 rounded-xl border border-stone-200 border-t-4 border-t-indigo-900 bg-white p-4 text-sm shadow-sm">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-stone-100 pb-2">
            <strong className="text-base text-indigo-950">{g.grievance_id}</strong>
            <span className="rounded-full bg-amber-100 px-2.5 py-0.5 text-xs font-semibold text-amber-900">
              {status(g.status)} · {t(lang, "due")} {new Date(g.due_at).toLocaleDateString(LOCALE[lang])}
            </span>
          </div>
          <ol className="mt-3 space-y-3 border-l-2 border-indigo-200 pl-4">
            {g.history.map((h, i) => (
              <li key={i} className="relative">
                <span className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-amber-500" />
                <div className="font-medium text-indigo-950"><span>{status(h.to)}</span> <span className="text-xs font-normal text-slate-500">({t(lang, `actor_${h.actor}` as Key) ?? h.actor})</span></div>
                {/* notes are written in English by the system or an officer */}
                {lang === "en" && h.note && <div className="text-xs text-slate-600">{h.note}</div>}
              </li>
            ))}
          </ol>
          {g.status === "PROVISIONALLY_CLOSED" && (
            <div className="mt-3 space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs">
              <div className="flex flex-wrap gap-2">
                {g.sensitive ? (
                  <input className="rounded border bg-white px-2 py-1" aria-label={t(lang, "caseCode")} placeholder={t(lang, "caseCode")} autoComplete="off" value={caseCode} onChange={(e) => setCaseCode(e.target.value)} />
                ) : (
                  <input className="rounded border bg-white px-2 py-1" aria-label={t(lang, "trackPhone")} placeholder={t(lang, "trackPhone")} value={phone} onChange={(e) => setPhone(e.target.value)} />
                )}
                <input className="flex-1 rounded border bg-white px-2 py-1" aria-label={t(lang, "disputeReason")} placeholder={t(lang, "disputeReason")} value={reason} onChange={(e) => setReason(e.target.value)} />
              </div>
              <div className="flex gap-2">
                <button type="button" onClick={() => void confirmFix()} className="rounded bg-emerald-700 px-3 py-1 font-semibold text-white">{t(lang, "confirmFix")}</button>
                <button type="button" onClick={() => void disputeFix()} className="rounded bg-red-700 px-3 py-1 font-semibold text-white">{t(lang, "disputeFix")}</button>
              </div>
            </div>
          )}
          {msg && <p role="status" className="mt-2 text-xs font-semibold text-emerald-700">{t(lang, msg.key)}: {status(msg.status)}</p>}
          {why && <WhyCard data={why} lang={lang} />}
        </div>
      )}
      {error && <p role="alert" className="mt-2 text-sm text-red-700">{t(lang, error)}</p>}
    </div>
  );
}
