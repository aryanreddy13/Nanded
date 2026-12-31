import type { Lang } from "../api/client";
import { LANG_LABELS, t } from "../i18n";
import { useLang } from "../i18n/useLang";

/** The one language choice of the site: three boxes in the top right corner of every page, for citizens and departments. */
export function LangPicker() {
  const [lang, setLang] = useLang();
  return (
    <div role="group" aria-label={t(lang, "navLanguage")} className="ml-auto flex shrink-0 rounded-xl border border-[#b9c5be] bg-white p-0.5 sm:w-52">
      {(Object.keys(LANG_LABELS) as Lang[]).map((l) => (
        <button key={l} type="button" lang={l} aria-pressed={l === lang} onClick={() => setLang(l)}
          className={`min-h-10 flex-1 rounded-[0.6rem] px-2 text-sm font-semibold transition-colors sm:text-base ${l === lang ? "bg-road text-white" : "text-ink hover:bg-road-tint"}`}>
          {LANG_LABELS[l]}
        </button>
      ))}
    </div>
  );
}
