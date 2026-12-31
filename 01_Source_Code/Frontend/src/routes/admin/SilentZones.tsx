import { api, type SilentZoneRow } from "../../api/client";
import { useLoad } from "../../utils/useLoad";
import { ListState, PageHead } from "./ui";

export function SilentZones() {
  const { data, failed, reload } = useLoad<SilentZoneRow[]>(() => api.silentZones());
  const flagged = data && data.filter((r) => r.flagged);
  return (
    <section>
      <PageHead title="Silent zones" note="Talukas that send far fewer complaints than expected. People there may not know how to complain, or may have given up." />
      <ListState data={flagged} failed={failed} reload={() => void reload()}
        empty={data?.length ? `No silent zones. All ${data.length} talukas are within the expected range.` : "No taluka figures yet."}>
        <ul className="sheet px-5">
          {(flagged ?? []).map((r) => (
            <li key={r.taluka} className="grid items-center gap-x-8 gap-y-2 border-b border-line py-4 last:border-0 md:grid-cols-[12rem_1fr_14rem]">
              <strong className="text-base font-semibold">{r.taluka}</strong>
              <div>
                <span aria-hidden="true" className="block h-2.5 rounded-sm bg-road-tint">
                  <span className="block h-full rounded-sm bg-road" style={{ width: `${Math.min(100, r.ratio * 100)}%` }} />
                </span>
                <p className="mt-1.5">{r.observed} complaints, {r.expected} expected</p>
              </div>
              <span className="text-soft">Reply time {r.response_gap_days >= 0 ? "+" : ""}{r.response_gap_days} days against average</span>
            </li>
          ))}
        </ul>
      </ListState>
    </section>
  );
}
