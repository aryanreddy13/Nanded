import { Link } from "react-router-dom";
import { Icon, type IconName } from "../../components/Icon";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";
import { NearbyIncidents } from "./NearbyIncidents";
import { SiteShell } from "./SiteShell";
import { WHATSAPP_URL } from "../../utils/callback";
import { HELPLINES } from "../../utils/helplines";

const ACTIONS: { to: string; icon: IconName; title: Key; note: Key }[] = [
  { to: "/track", icon: "search", title: "homeTrack", note: "homeTrackNote" },
  { to: "/track", icon: "bell", title: "homeRemind", note: "homeRemindNote" },
  { to: "/call", icon: "phone", title: "homeCall", note: "homeCallNote" },
];

/** The front door: what a citizen can do here, and who to call in an emergency. */
export function Home() {
  const [lang] = useLang();
  return (
    <SiteShell>
      <main>
        <div className="page-top"><div className="mx-auto grid max-w-6xl items-center gap-x-16 gap-y-12 px-5 py-14 md:px-8 lg:grid-cols-[1.1fr_1fr] lg:py-24">
          <div className="on-dark">
            <h1 className="display text-[clamp(2.75rem,5.6vw,4.75rem)]">{t(lang, "homeTitle")}</h1>
            <p className="mt-5 max-w-[42ch] text-[1.25rem] leading-snug">{t(lang, "homeSub")}</p>
            <Link to="/citizen" className="btn btn-act mt-8 min-h-14 px-7 text-[1.1875rem]"><Icon name="pen" />{t(lang, "homePost")}</Link>
          </div>
          <ul className="sheet divide-y divide-line text-ink">
            {ACTIONS.map((a) => (
              <li key={a.title}>
                <Link to={a.to} className="flex items-center gap-4 px-5 py-5 first:rounded-t-xl hover:bg-road-tint md:px-6">
                  <span className="text-road"><Icon name={a.icon} size={26} /></span>
                  <span>
                    <span className="block text-[1.1875rem] leading-tight font-semibold">{t(lang, a.title)}</span>
                    <span className="mt-0.5 block text-soft">{t(lang, a.note)}</span>
                  </span>
                </Link>
              </li>
            ))}
            <li>
              <a href={WHATSAPP_URL} target="_blank" rel="noreferrer" className="flex items-center gap-4 rounded-b-xl px-5 py-5 hover:bg-road-tint md:px-6">
                <span className="text-road"><Icon name="whatsapp" size={26} /></span>
                <span>
                  <span className="block text-[1.1875rem] leading-tight font-semibold">{t(lang, "waChat")}</span>
                  <span className="mt-0.5 block text-soft">{t(lang, "waNote")}</span>
                </span>
              </a>
            </li>
          </ul>
        </div></div>
        <div className="mx-auto max-w-6xl space-y-6 px-5 pt-2 md:px-8">
          <NearbyIncidents />
          <EmergencyLine />
        </div>
      </main>
    </SiteShell>
  );
}

/** Calling for help never needs a login. */
export function EmergencyLine() {
  const [lang] = useLang();
  return (
    <section aria-label={t(lang, "homeEmergency")} className="border-t border-line py-6">
      <p className="font-medium">{t(lang, "homeEmergency")}</p>
      <ul className="mt-3 grid gap-x-8 sm:grid-cols-2">
        {HELPLINES.map((n) => (
          <li key={n}>
            <a href={`tel:${n}`} className="flex min-h-11 items-center gap-3 hover:underline">
              <span className="w-16 shrink-0 text-[1.125rem] font-bold text-red-600">{n}</span> <span>{t(lang, `help${n}`)}</span>
            </a>
          </li>
        ))}
      </ul>
    </section>
  );
}
