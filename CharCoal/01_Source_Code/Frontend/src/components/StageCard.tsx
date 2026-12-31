import type { Lang, Stage } from "../api/client";
import { t, type Key } from "../i18n";
import { indianDay } from "./Deadlines";

/** For the citizen: which level watches the complaint now, by when an answer is expected and what happened to get there. */
export function StageCard({ stage, lang }: { stage: Stage; lang: Lang }) {
  return (
    <section aria-label={t(lang, "stage")} className={`mt-6 max-w-2xl rounded-2xl p-5 ${stage.level === "authority" ? "bg-red-tint" : "bg-marigold-tint"}`}>
      <h3 className="text-base font-bold">{t(lang, `stage_${stage.level}` as Key)}</h3>
      {stage.expected_by && <p className="mt-1">{t(lang, "stageBy")}: <strong className="font-semibold">{indianDay(stage.expected_by, lang)}</strong></p>}
      {stage.times.length > 0 && (
        <ol className="mt-4 space-y-2 border-l-2 border-ink/25 pl-4">
          {stage.times.map((x, i) => <li key={i}>{t(lang, `stageDid_${x.what}` as Key)}<span className="block text-xs text-soft">{indianDay(x.at, lang)}</span></li>)}
        </ol>
      )}
    </section>
  );
}
