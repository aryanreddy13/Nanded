import type { Lang } from "../api/client";
import { LANG_LABELS } from "../i18n";

export function LangPicker({ lang, onPick }: { lang: Lang; onPick: (l: Lang) => void }) {
  return (Object.keys(LANG_LABELS) as Lang[]).map((l) => (
    <button key={l} type="button" lang={l} aria-pressed={l === lang} onClick={() => onPick(l)}
      className={`rounded-lg px-2.5 py-1 text-xs font-semibold ${l === lang ? "bg-indigo-900 text-white" : "border border-stone-200 bg-white text-slate-700 hover:bg-stone-50"}`}>{LANG_LABELS[l]}</button>
  ));
}
