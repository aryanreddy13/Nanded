import { useEffect, useRef, useState } from "react";
import type { Lang, SameChoice, SameMatch, UrgentReason } from "../api/client";
import { t, type Key } from "../i18n";
import { Icon } from "./Icon";

export const peopleText = (n: number, lang: Lang) => (n === 1 ? t(lang, "peopleOne") : t(lang, "peopleMany").replace("{n}", n.toLocaleString("en-IN")));

/** How many different citizens reported this. Nothing for a confidential case, whose count is never sent. */
export function People({ n, lang, small }: { n?: number | null; lang: Lang; small?: boolean }) {
  if (!n) return null;
  return (
    <p className={`flex w-fit items-center gap-1.5 font-semibold text-road-deep ${small ? "text-xs" : "mb-2"}`}>
      <Icon name="people" size={small ? 16 : 20} />{peopleText(n, lang)}
    </p>
  );
}

/** The numbers to call. Help never waits for the portal. */
export function CallNow({ lang }: { lang: Lang }) {
  return (
    <div role="alert" className="rounded-2xl bg-red-600 p-5 text-white">
      <p className="font-semibold">{t(lang, "smCall")}</p>
      <div className="mt-3 flex flex-wrap gap-3">
        {["112", "108"].map((n) => <a key={n} href={`tel:${n}`} className="btn min-h-12 bg-white px-6 text-[1.25rem] font-bold text-red-600"><Icon name="phone" />{n}</a>)}
      </div>
    </div>
  );
}

export const REASONS: [UrgentReason, Key][] = [["danger", "smDanger"], ["worse", "smWorse"], ["near_site", "smNear"], ["other", "smOther"]];
export function UrgentReasons({ lang, busy, onPick }: { lang: Lang; busy: boolean; onPick: (r: UrgentReason) => void }) {
  return (
    <fieldset className="mt-4">
      <legend className="font-semibold">{t(lang, "smWhy")}</legend>
      <div className="mt-2 grid gap-2">
        {REASONS.map(([r, key]) => <button key={r} type="button" disabled={busy} onClick={() => onPick(r)} className="btn btn-quiet w-full justify-start text-left">{t(lang, key)}</button>)}
      </div>
    </fieldset>
  );
}

const LABEL: Record<SameChoice, Key> = { details: "smDetails", urgent: "smUrgent", same: "smJoin", help: "smHelp", different: "smDifferent" };

/** The text is also read out on the phone, so it begins with what the card already has as its title. */
const withoutTitle = (m: SameMatch) => m.text.replace(!m.sure ? /^[^?]*\?\s*/ : m.kind === "mine" ? /^[^:]*:\s*/ : /^$/, "");

/** A case that may be about the same problem, and what the citizen can do about it. */
export function SameCard({ match, lang, busy, onPick }: { match: SameMatch; lang: Lang; busy: boolean; onPick: (c: SameChoice, reason?: UrgentReason) => void }) {
  const [asks, setAsks] = useState(false);
  const box = useRef<HTMLElement | null>(null);
  useEffect(() => { box.current?.focus(); box.current?.scrollIntoView?.({ block: "center", behavior: "smooth" }); }, []);
  return (
    <section ref={box} tabIndex={-1} aria-labelledby="same-title" className="sheet arrive p-5 outline-none md:p-6">
      <People n={match.people} lang={lang} />
      <h2 id="same-title" className="text-[1.5rem] leading-tight font-bold">{t(lang, !match.sure ? "smMineAsk" : match.kind === "mine" ? "smMine" : "smArea")}</h2>
      {match.area_title && <p className="mt-1 font-semibold">{match.area_title}</p>}
      <p className="mt-3">{withoutTitle(match)}</p>
      <div className="mt-5 grid gap-2.5">
        {match.choices.map((c, i) => (
          <div key={c}>
            <button type="button" disabled={busy} aria-expanded={c === "urgent" ? asks : undefined} onClick={() => (c === "urgent" ? setAsks(!asks) : onPick(c))}
              className={`btn w-full ${i === 0 ? "btn-primary" : c === "help" ? "btn-danger" : "btn-quiet"}`}>{t(lang, LABEL[c])}</button>
            {c === "help" && <p className="mt-1 text-xs text-soft">{t(lang, "smHelpNote")}</p>}
            {c === "urgent" && asks && <UrgentReasons lang={lang} busy={busy} onPick={(r) => onPick("urgent", r)} />}
          </div>
        ))}
      </div>
    </section>
  );
}
