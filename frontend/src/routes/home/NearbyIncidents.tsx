import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ApiError, api, type NearIncident } from "../../api/client";
import { People } from "../../components/SameProblem";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { useCitizen } from "../../utils/useCitizen";
import { mayLocate, whereAmI } from "../../utils/whereAmI";

/** Area incidents the supervisor announced, for people nearby. The position is used only if it was allowed before. */
export function NearbyIncidents() {
  const [lang] = useLang();
  const me = useCitizen();
  const [near, setNear] = useState<NearIncident[]>([]);
  const [joined, setJoined] = useState<Record<string, number | null>>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Key | null>(null);

  useEffect(() => {
    let live = true;
    void (async () => {
      const spot = (await mayLocate()) ? await whereAmI() : null;
      const found = await api.areaNear({ language: lang, ...(spot ? { lat: spot.lat, lon: spot.lon } : {}) }).catch(() => []);
      if (live) setNear(found);
    })();
    return () => { live = false; };
  }, [lang]);

  async function join(id: string) {
    setBusy(true); setError(null);
    try {
      const r = await api.join(id, { phone: me?.phone || undefined, language: lang });
      setJoined((all) => ({ ...all, [id]: r.people }));
    } catch (e) { setError(e instanceof ApiError ? "errState" : "errNetwork"); } finally { setBusy(false); }
  }

  if (!near.length) return null;
  return (
    <section aria-label={t(lang, "smNearby")} className="space-y-3 pt-6">
      {near.map((n) => (
        <article key={n.area_id} className="flex flex-wrap items-center justify-between gap-x-8 gap-y-4 rounded-2xl bg-road-tint p-5 md:p-6">
          <div className="min-w-0">
            <People n={joined[n.grievance_id] ?? n.people} lang={lang} />
            <h2 className="text-[1.5rem] leading-tight font-bold">{n.area_title}</h2>
            <p className="mt-1">{[n.problem, n.place, n.department, n.status_text].filter(Boolean).join(" · ")}</p>
          </div>
          {n.grievance_id in joined ? <p role="status" className="max-w-[36ch] font-semibold">{t(lang, "smJoined")} <Link className="link" to="/track">{n.grievance_id}</Link></p>
            : me ? <button type="button" disabled={busy} onClick={() => void join(n.grievance_id)} className="btn btn-primary min-h-12 px-6">{t(lang, "smJoin")}</button>
              : <Link to="/login?next=/" className="btn btn-primary min-h-12 px-6">{t(lang, "smLoginJoin")}</Link>}
        </article>
      ))}
      {error && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">{t(lang, error)}</p>}
    </section>
  );
}
