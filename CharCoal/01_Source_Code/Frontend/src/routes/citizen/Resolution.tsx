import { useEffect, useState } from "react";
import { BASE, api, type Lang, type VerificationView } from "../../api/client";
import { indianDay } from "../../components/Deadlines";
import { t } from "../../i18n";

function Photo({ url, name }: { url: string; name: string }) {
  return (
    <figure>
      <a href={BASE + url} target="_blank" rel="noreferrer" className="block overflow-hidden rounded-xl bg-road-tint"><img src={BASE + url} alt={name} className="max-h-80 w-full object-contain" /></a>
      <figcaption className="mt-1 text-soft">{name}</figcaption>
    </figure>
  );
}

/** What the officer reported as done, next to the complaint, so that the citizen can judge it before answering. */
export function Resolution({ id, lang, mine, proof, blocked, onError }: {
  id: string; lang: Lang; /** The login already proves whose case it is. */ mine: boolean;
  proof: () => { phone?: string; case_token?: string }; blocked: () => boolean; onError: (e: unknown) => void;
}) {
  const [data, setData] = useState<VerificationView | null>(null);
  const [busy, setBusy] = useState(false);

  async function load(quiet = false) {
    setBusy(true);
    try { setData(await api.resolution(id, quiet ? {} : proof())); } catch (e) { if (!quiet) onError(e); } finally { setBusy(false); }
  }
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (mine) void load(true); }, [id, mine]);

  const last = data?.cycles.find((c) => c.report);
  if (!data) return <button type="button" disabled={busy} onClick={() => { if (!blocked()) void load(); }} className="btn btn-quiet mt-10">{t(lang, "resShow")}</button>;
  if (!last?.report) return null;
  const photos = last.evidence.filter((e) => e.url);
  return (
    <section aria-label={t(lang, "resTitle")} className="sheet mt-10 p-5 md:p-7">
      <h2 className="text-[1.5rem] leading-tight font-bold">{t(lang, "resTitle")}</h2>
      <p className="mt-2 text-base whitespace-pre-wrap">{last.report.action_text}</p>
      <p className="mt-1 text-soft">{t(lang, "resOn")}: {indianDay(last.report.created_at, lang)}</p>
      {data.complaint?.description && <p className="mt-4"><span className="font-semibold">{t(lang, "resComplaint")}: </span>{data.complaint.description}</p>}
      {photos.length + (data.complaint?.photos.length ?? 0) > 0 ? (
        <div className="mt-4 grid gap-4 sm:grid-cols-2">
          {data.complaint?.photos.map((u) => <Photo key={u} url={u} name={t(lang, "resYourPhoto")} />)}
          {photos.map((e) => <Photo key={e.id} url={e.url!} name={t(lang, e.stage === "before" ? "resBefore" : "resAfter")} />)}
        </div>
      ) : data.complaint?.description === null && <p className="mt-4 text-soft">{t(lang, "resNoPhotos")}</p>}
      {last.citizen_answer?.answer === "REJECTED" && <p className="mt-4 font-medium">{t(lang, "resRejected")}: {last.citizen_answer.reason}</p>}
    </section>
  );
}
