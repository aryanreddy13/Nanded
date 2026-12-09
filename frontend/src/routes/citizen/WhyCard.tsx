import type { WhyCardData } from "../../api/client";
import { RecBadge } from "../../components/Badge";

export function WhyCard({ data }: { data: WhyCardData }) {
  return (
    <div className="mt-3 rounded border border-sky-200 bg-sky-50 p-3 text-sm">
      <div className="mb-1 flex items-center gap-1 font-semibold">
        <span>Why this routing?</span>
        <RecBadge text={data.label} />
      </div>
      <p className="text-slate-700">{data.routed_because}</p>
      <p className="mt-1 text-xs text-slate-600">
        Estimated window: {data.eta_range[0]} to {data.eta_range[1]}
      </p>
      {data.top_precedents.length > 0 && (
        <ul className="mt-2 list-disc pl-5 text-xs text-slate-700">
          {data.top_precedents.map((p) => (
            <li key={p.id}>
              {p.id}: {p.outcome} {p.resolution_days != null ? `(${p.resolution_days}d)` : ""}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
