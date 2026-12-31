import { Link } from "react-router-dom";
import { Bridge, Car, Hills } from "../../components/Bridge";
import { Stone } from "../../components/Stone";
import { t, type Key } from "../../i18n";
import { useLang } from "../../i18n/useLang";

const STEPS = [1, 2, 3, 4] as const;
const PROMISES = [1, 2, 3] as const;

/** The four stages of a complaint, as stones on a bridge, and what a citizen can rely on. */
export function Journey() {
  const [lang] = useLang();
  const digit = (n: number) => new Intl.NumberFormat(lang === "en" ? "en-IN" : `${lang}-IN-u-nu-deva`).format(n);
  const say = (k: string) => t(lang, k as Key);
  return (
    <>
      <div className="trip bg-road-tint"><div className="trip-scene">
        <Hills />
        <div className="relative mx-auto grid h-24 w-full max-w-6xl grid-cols-4 gap-8 px-8 max-md:invisible">
          {STEPS.map((n) => (
            <div key={n} className={`rise trip-stone trip-${n} flex items-end`} style={{ transitionDelay: `${120 + n * 90 - (n > 2 ? 30 : 0)}ms` }}>
              <Stone cap={null} className="h-24 w-[4.75rem] !shadow-none"><span className="text-[2rem] leading-none font-bold">{digit(n)}</span></Stone>
            </div>
          ))}
        </div>
        <div className="relative">
          <Car className="car-track" />
          <Bridge />
        </div>
      <section className="on-dark flex-1 bg-road-deep text-white">
        <ol className="trip-steps mx-auto grid max-w-6xl gap-8 px-5 pt-10 pb-16 md:grid-cols-4 md:px-8 md:pt-12 md:pb-20">
          {STEPS.map((n) => (
            <li key={n} className={`trip-step trip-${n} flex gap-4 md:block`}>
              <Stone cap={null} className="h-16 w-13 shrink-0 md:hidden"><span className="text-xl leading-none font-bold text-ink">{digit(n)}</span></Stone>
              <div>
                <h2 className="text-[1.375rem] leading-tight font-bold">{say(`step${n}`)}</h2>
                <p className="mt-1.5 max-w-[30ch] text-[#cfe3da]">{say(`step${n}d`)}</p>
              </div>
            </li>
          ))}
        </ol>
      </section>
      </div></div>

      <section className="mx-auto max-w-6xl px-5 py-16 md:px-8 md:py-24">
        <h2 className="scroll-fade display text-[clamp(2rem,4vw,3.25rem)]"><span className="mark">{t(lang, "promiseTitle")}</span></h2>
        <dl className="mt-8 md:mt-10">
          {PROMISES.map((n) => (
            <div key={n} className="scroll-fade grid gap-x-10 gap-y-1 border-t border-line py-6 md:grid-cols-2 md:py-7">
              <dt className="text-[1.5rem] leading-tight font-semibold">{say(`promise${n}`)}</dt>
              <dd className="max-w-[52ch] text-soft">{say(`promise${n}d`)}</dd>
            </div>
          ))}
        </dl>
      </section>

      <footer className="bg-road-tint pb-24 md:pb-0">
        <div className="mx-auto flex max-w-6xl flex-col gap-x-10 gap-y-3 px-5 py-8 md:flex-row md:items-center md:px-8">
          <Link className="link" to="/call">{t(lang, "callInvite")}</Link>
          <Link className="link" to="/track">{t(lang, "trackInvite")}</Link>
          <strong className="font-semibold md:ml-auto">{t(lang, "emergency")}</strong>
        </div>
      </footer>
    </>
  );
}
