import type { Lang, WhyCardData } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { t } from "../../i18n";

export function WhyCard({ data, lang = "en" }: { data: WhyCardData; lang?: Lang }) {
  return (
    <div className="mt-3 rounded border border-sky-200 bg-sky-50 p-3 text-sm">
      <div className="mb-1 flex items-center gap-1 font-semibold">
        <span>{t(lang, "whyTitle")}</span>
        <RecBadge text={lang === "en" ? data.label : t(lang, "recommendation")} />
      </div>
      <p className="text-slate-700">{data.routed_because}</p>
      <p className="mt-1 text-xs text-slate-600">
        {t(lang, "etaWindow")}: {data.eta_range[0]} {t(lang, "etaTo")} {data.eta_range[1]}
      </p>
      {data.top_precedents.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-xs text-slate-700">
          {data.top_precedents.map((p) => (
            <li key={p.id}>
              {p.id}: {lang === "en" ? p.outcome : t(lang, "similarCase")} {p.resolution_days != null ? `(${p.resolution_days} ${t(lang, "days")})` : ""}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
