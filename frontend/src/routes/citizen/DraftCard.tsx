import { useState } from "react";
import type { Draft, Lang } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { t } from "../../i18n";

interface Props {
  draft: Draft;
  lang: Lang;
  onConfirm: () => void;
  onPickTaluka?: (taluka: string) => void;
  onPickCategory?: (categoryId: string) => void;
  onSubmitUnverified?: () => void;
  onSubmitHumanReview?: () => void;
  busy: boolean;
}

export function DraftCard({ draft, lang, onConfirm, onPickTaluka, onPickCategory, onSubmitUnverified, onSubmitHumanReview, busy }: Props) {
  const [filter, setFilter] = useState("");
  const cat = draft.category_suggestion;
  const options = (draft.taluka_options ?? []).filter((o) =>
    o.label.toLowerCase().includes(filter.trim().toLowerCase()),
  );

  return (
    <div className="rounded-xl border border-stone-200 border-t-4 border-t-amber-500 bg-white p-4 shadow-sm">
      <h3 className="mb-2 font-bold text-indigo-950">{t(lang, "draft")}</h3>
      {draft.emergency && draft.emergency_banner && (
        <div role="alert" className="mb-2 rounded border border-red-400 bg-red-50 p-2 text-sm font-semibold text-red-800">
          {draft.emergency_banner}
        </div>
      )}
      {draft.shield && <p className="mb-2 rounded bg-violet-50 p-2 text-sm text-violet-800">{t(lang, "shield")}</p>}
      <p className="mb-2 whitespace-pre-wrap text-sm">{draft.description}</p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        <dt className="text-slate-500">{t(lang, "category")}</dt>
        <dd>{cat ? <>{cat.label}<RecBadge text={t(lang, "recommendation")} /></> : "—"}</dd>
        <dt className="text-slate-500">{t(lang, "place")}</dt>
        <dd>{[draft.location.locality, draft.location.taluka].filter(Boolean).join(", ") || "—"}</dd>
        <dt className="text-slate-500">{t(lang, "urgency")}</dt>
        <dd>{t(lang, `urg_${draft.urgency}` as Parameters<typeof t>[1]) || draft.urgency}</dd>
        {draft.missing_details.length > 0 && (
          <>
            <dt className="text-slate-500">{t(lang, "missing")}</dt>
            <dd>{draft.missing_details.map((m) => t(lang, `missing_${m}` as Parameters<typeof t>[1]) || m).join(", ")}</dd>
          </>
        )}
      </dl>

      {(draft.category_options?.length ?? 0) > 0 && (
        <div className="mt-3 rounded border border-sky-200 bg-sky-50 p-2">
          <div className="flex flex-wrap gap-1.5">
            {draft.category_options!.map((opt) => (
              <button
                key={opt.category_id}
                type="button"
                disabled={busy}
                onClick={() => onPickCategory?.(opt.category_id)}
                className="rounded border bg-white px-2 py-1 text-xs hover:bg-sky-100"
              >
                {opt.label}
              </button>
            ))}
          </div>
          {draft.allow_human_review_submit && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onSubmitHumanReview?.()}
              className="mt-2 rounded border border-sky-400 bg-white px-3 py-1 text-xs font-medium text-sky-900 hover:bg-sky-100"
            >
              {t(lang, "submitHuman")}
            </button>
          )}
        </div>
      )}

      {(draft.taluka_options?.length ?? 0) > 0 && (
        <div className="mt-3 rounded border border-amber-200 bg-amber-50 p-2">
          <input
            type="search"
            className="mb-2 w-full rounded border bg-white px-2 py-1 text-xs"
            placeholder={t(lang, "searchTaluka")}
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <div className="flex flex-wrap gap-1.5">
            {options.map((opt) => (
              <button
                key={opt.id}
                type="button"
                disabled={busy}
                onClick={() => onPickTaluka?.(opt.id)}
                className="rounded border bg-white px-2 py-1 text-xs hover:bg-sky-50"
              >
                {opt.label}
              </button>
            ))}
          </div>
          {draft.allow_unverified_location && (
            <button
              type="button"
              disabled={busy}
              onClick={() => onSubmitUnverified?.()}
              className="mt-2 rounded border border-amber-400 bg-white px-3 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100"
            >
              {t(lang, "notListed")}
            </button>
          )}
        </div>
      )}

      <button
        className="mt-3 rounded bg-emerald-600 px-4 py-2 text-white disabled:cursor-not-allowed disabled:bg-slate-300"
        disabled={!draft.ready_to_confirm || busy}
        onClick={onConfirm}
      >
        {t(lang, "confirm")}
      </button>
    </div>
  );
}
