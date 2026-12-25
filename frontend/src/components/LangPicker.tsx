import type { Lang } from "../api/client";
import { LANG_LABELS } from "../i18n";

export function LangPicker({ lang, onPick }: { lang: Lang; onPick: (l: Lang) => void }) {
  return (
    <div className="inline-flex rounded-xl bg-white/70 p-1">
      {(Object.keys(LANG_LABELS) as Lang[]).map((l) => (
        <button key={l} type="button" lang={l} aria-pressed={l === lang} onClick={() => onPick(l)}
          className={`min-h-10 rounded-lg px-3.5 font-semibold transition-colors ${l === lang ? "bg-ink text-white" : "text-ink hover:bg-white"}`}>
          {LANG_LABELS[l]}
        </button>
      ))}
    </div>
  );
}
