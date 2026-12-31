import { useState } from "react";
import type { CategoryOption, Lang, PlaceOption } from "../api/client";
import { t } from "../i18n";

interface Props {
  lang: Lang;
  busy: boolean;
  places?: PlaceOption[];
  categories?: CategoryOption[];
  onPlace: (id: string, label: string) => void;
  onCategory: (id: string, label: string) => void;
  onNotListed?: () => void;
}

/** Yes or no to "Is your complaint about this?". */
export function GuessAnswer({ lang, busy, guess, onAnswer }: {
  lang: Lang; busy: boolean; guess?: CategoryOption | null; onAnswer: (text: string, label: string) => void;
}) {
  if (!guess) return null;
  return (
    <div className="flex flex-wrap gap-2">
      <button type="button" disabled={busy} className="btn btn-primary" onClick={() => onAnswer(guess.category_id, t(lang, "guessYes"))}>{t(lang, "guessYes")}</button>
      <button type="button" disabled={busy} className="btn btn-quiet" onClick={() => onAnswer("no", t(lang, "guessNo"))}>{t(lang, "guessNo")}</button>
    </div>
  );
}

/** The complaint types that fit best, below the question that asks for one. */
export function CategoryAnswer({ busy, options, onAnswer }: { busy: boolean; options?: CategoryOption[]; onAnswer: (id: string, label: string) => void }) {
  if (!options?.length) return null;
  return (
    <div className="flex flex-col items-start gap-2">
      {options.map((c) => <button key={c.category_id} type="button" disabled={busy} onClick={() => onAnswer(c.category_id, c.label)} className="btn btn-quiet text-left">{c.label}</button>)}
    </div>
  );
}

/** What the assistant's question asks the citizen to choose from: a complaint type, or a taluka by district. */
export function Choices({ lang, busy, places = [], categories = [], onPlace, onCategory, onNotListed }: Props) {
  const [filter, setFilter] = useState("");
  const wanted = filter.trim().toLowerCase();
  const groups = new Map<string, PlaceOption[]>();
  for (const p of places) {
    if (`${p.label} ${p.id} ${p.group ?? ""} ${p.also ?? ""}`.toLowerCase().includes(wanted)) {
      groups.set(p.group ?? "", [...(groups.get(p.group ?? "") ?? []), p]);
    }
  }

  return (
    <>
      {categories.length > 0 && (
        <div>
          <p className="mb-2.5 font-semibold">{t(lang, "pickCategory")}</p>
          <div className="flex flex-wrap gap-2">
            {categories.map((c) => (
              <button key={c.category_id} type="button" disabled={busy} onClick={() => onCategory(c.category_id, c.label)} className="btn btn-quiet btn-sm text-left">
                {c.label}
              </button>
            ))}
          </div>
        </div>
      )}
      {places.length > 0 && (
        <div>
          <p className="mb-2.5 font-semibold">{t(lang, "pickTaluka")}</p>
          <div className="overflow-hidden rounded-xl border border-line">
            <input type="search" className="block w-full border-b border-line px-4 py-3" aria-label={t(lang, "searchTaluka")} placeholder={t(lang, "searchTaluka")}
              value={filter} onChange={(e) => setFilter(e.target.value)} />
            <div tabIndex={-1} className="max-h-72 overflow-y-auto overscroll-contain">
              {[...groups].map(([group, items]) => (
                <div key={group} role="group" aria-label={group || undefined}>
                  {group && <p aria-hidden="true" className="sticky top-0 bg-road-tint px-4 py-1.5 text-xs font-semibold text-road-deep">{group}</p>}
                  {items.map((p) => (
                    <button key={p.id} type="button" disabled={busy} onClick={() => onPlace(p.id, p.label)}
                      className="block min-h-11 w-full px-4 py-2 text-left font-medium hover:bg-road-tint focus-visible:-outline-offset-3">
                      {p.label}
                    </button>
                  ))}
                </div>
              ))}
              {groups.size === 0 && <p role="status" className="p-4 text-soft">{t(lang, "noPlace")}</p>}
            </div>
          </div>
          {onNotListed && (
            <button type="button" disabled={busy} onClick={onNotListed} className="link mt-3 text-left">{t(lang, "notListed")}</button>
          )}
        </div>
      )}
    </>
  );
}
