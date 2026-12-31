import type { Lang, WhyCardData } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { t } from "../../i18n";

export function WhyCard({ data, lang = "en" }: { data: WhyCardData; lang?: Lang }) {
  return (
    <section className="border-t border-line py-5">
      <h3 className="text-base font-bold">
        {t(lang, "whyTitle")}
        <RecBadge text={lang === "en" ? data.label : t(lang, "recommendation")} />
      </h3>
      <p className="mt-1.5 max-w-[65ch]">{data.routed_because}</p>
      <p className="mt-1.5 text-soft">
        {t(lang, "etaWindow")}: {data.eta_range[0]} {t(lang, "etaTo")} {data.eta_range[1]}
      </p>
      {data.top_precedents.length > 0 && (
        <ul className="mt-2 space-y-1 text-soft">
          {data.top_precedents.map((p) => (
            <li key={p.id}>
              {p.id}: {lang === "en" ? p.outcome : t(lang, "similarCase")} {p.resolution_days != null ? `(${p.resolution_days} ${t(lang, "days")})` : ""}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
