import type { DepartmentProgress as Item, Lang } from "../api/client";
import { t } from "../i18n";
import { indianDay } from "./Deadlines";
import { SolarSystem, TaskState } from "./SolarSystem";

/** For the citizen: which departments work on the case and how far each one is. */
export function DepartmentProgress({ items, caseId, lang }: { items: Item[]; caseId: string; lang: Lang }) {
  const done = items.filter((i) => i.status === "COMPLETED").length;
  return (
    <section aria-label={t(lang, "deptWork")} className="mt-10 max-w-3xl">
      <h2 className="text-[1.5rem] leading-tight font-bold">{t(lang, "deptWork")}</h2>
      <p className="mt-1 mb-4 text-soft">{t(lang, "deptWorkNote")} {done}/{items.length} {t(lang, "deptDone")}</p>
      <SolarSystem caseId={caseId} lang={lang} items={items.map((i) => ({ ...i, name: i.department_name[lang], waiting: i.waiting_for.map((w) => w[lang]) }))} />
      <ol className="sheet mt-3 px-5">
        {items.map((i) => (
          <li key={i.number} className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 border-b border-line py-3 last:border-0">
            <span><strong className="font-semibold">{i.number}. {i.department_name[lang]}</strong>{i.primary && <span className="text-soft"> ({t(lang, "mainDept")})</span>}
              {i.waiting_for.length > 0 && <span className="block text-soft">{t(lang, "waitsFor")}: {i.waiting_for.map((w) => w[lang]).join(", ")}</span>}
              {i.completed_at && <span className="block text-soft">{indianDay(i.completed_at, lang)}</span>}</span>
            <TaskState status={i.status} lang={lang} />
          </li>
        ))}
      </ol>
    </section>
  );
}
