import type { Draft, Lang } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { t } from "../../i18n";

interface Props { draft: Draft; lang: Lang; onConfirm: () => void; busy: boolean }

export function DraftCard({ draft, lang, onConfirm, busy }: Props) {
  const cat = draft.category_suggestion;
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h3 className="mb-2 font-semibold">{t(lang, "draft")}</h3>
      {draft.shield && <p className="mb-2 rounded bg-violet-50 p-2 text-sm text-violet-800">{t(lang, "shield")}</p>}
      <p className="mb-2 whitespace-pre-wrap text-sm">{draft.description}</p>
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm">
        <dt className="text-slate-500">{t(lang, "category")}</dt>
        <dd>{cat ? <>{cat.label}<RecBadge text={t(lang, "recommendation")} /></> : "—"}</dd>
        <dt className="text-slate-500">{t(lang, "place")}</dt>
        <dd>{[draft.location.locality, draft.location.taluka].filter(Boolean).join(", ") || "—"}</dd>
        {draft.missing_details.length > 0 && (<><dt className="text-slate-500">{t(lang, "missing")}</dt><dd>{draft.missing_details.join(", ")}</dd></>)}
      </dl>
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
