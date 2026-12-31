import type { ReactNode } from "react";
import type { CasePolicyChange, Lang } from "../api/client";
import { t } from "../i18n";
import { indianDay } from "./Deadlines";

function Line({ name, from, to, lang }: { name: string; from: ReactNode; to: ReactNode; lang: Lang }) {
  return (
    <div>
      <dt className="text-xs text-soft">{name}</dt>
      <dd>{from !== to && from != null && <><s className="text-soft"><span className="sr-only">{t(lang, "ruleWas")} </span>{from}</s> <span aria-hidden="true">→</span> </>}<strong className="font-semibold">{to}</strong></dd>
    </div>
  );
}

/** What each change of the rules did to this complaint: who has it, by when, and what is asked. Newest first. */
export function PolicyChanges({ changes, lang }: { changes: CasePolicyChange[]; lang: Lang }) {
  return (
    <section aria-label={t(lang, "rulesChanged")} className="mt-6 max-w-2xl rounded-2xl bg-road-tint p-5">
      <h3 className="text-base font-bold">{t(lang, "rulesChanged")}</h3>
      <p className="mt-1">{t(lang, "rulesChangedNote")}</p>
      <ol className="mt-4 space-y-4">
        {[...changes].reverse().map((c) => (
          <li key={c.version} className="border-t border-ink/15 pt-3">
            <p className="font-semibold">V{c.version}, {indianDay(c.at, lang)}</p>
            <dl className="mt-2 grid gap-3 sm:grid-cols-2">
              <Line name={t(lang, "ruleDept")} from={c.department[0]?.[lang] ?? null} to={c.department[1]?.[lang] ?? null} lang={lang} />
              <Line name={t(lang, "ruleDue")} from={indianDay(c.due_at[0], lang)} to={indianDay(c.due_at[1], lang)} lang={lang} />
              {c.asks.length > 0 && <div className="sm:col-span-2"><dt className="text-xs text-soft">{t(lang, "ruleAsk")}</dt><dd className="font-semibold">{c.asks.map((q) => q.prompt[lang]).join(" · ")}</dd></div>}
            </dl>
          </li>
        ))}
      </ol>
    </section>
  );
}
