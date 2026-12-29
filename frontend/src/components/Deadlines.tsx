import type { Deadlines as Data, Lang } from "../api/client";
import { t, type Key } from "../i18n";

const LOCALE: Record<Lang, string> = { en: "en-IN", hi: "hi-IN", mr: "mr-IN" };
/** Deadlines are Indian calendar days, wherever the reader is. */
export const indianDay = (iso: string, lang: Lang) =>
  new Date(iso).toLocaleDateString(LOCALE[lang], { day: "numeric", month: "long", year: "numeric", timeZone: "Asia/Kolkata" });

/** The original deadline of a reopened case and, apart from it, one for every rework. */
export function Deadlines({ data, lang }: { data: Data; lang: Lang }) {
  const rows = [
    { key: "original", name: t(lang, "originalDeadline"), start: "submittedOn" as Key, ...data.original },
    ...data.rework.map((r) => ({ key: `rework-${r.round}`, name: `${t(lang, "reworkDeadline")}${data.rework.length > 1 ? ` ${r.round}` : ""}`, start: "reopenedOn" as Key, ...r })),
  ];
  return (
    <section aria-label={t(lang, "deadlines")} className="mt-6 max-w-2xl rounded-2xl border border-line bg-white p-5">
      <h3 className="mb-2 text-base font-bold">{t(lang, "deadlines")}</h3>
      <ul className="space-y-3">
        {rows.map((r) => (
          <li key={r.key} className="flex flex-wrap items-baseline justify-between gap-x-6">
            <span><span className="font-semibold">{r.name}: {indianDay(r.due_at, lang)}</span>
              <span className="block text-soft">{t(lang, r.start)}: {indianDay(r.from, lang)}</span></span>
            <span className={r.status === "missed" ? "font-semibold text-red-600" : "font-medium"}>{t(lang, `dl_${r.status}` as Key)}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}
