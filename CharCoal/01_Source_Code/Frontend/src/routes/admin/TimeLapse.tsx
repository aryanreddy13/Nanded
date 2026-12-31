import { useEffect, useState } from "react";
import { api, type TimelineBucket } from "../../api/client";
import { Icon } from "../../components/Icon";
import { PageHead } from "./ui";

export function TimeLapse() {
  const [buckets, setBuckets] = useState<TimelineBucket[]>([]);
  const [idx, setIdx] = useState(0);
  const [failed, setFailed] = useState(false);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    api.timeline("week").then((b) => {
      setBuckets(b);
      setIdx(0);
    }).catch(() => setFailed(true));
  }, []);

  useEffect(() => {
    if (!playing || buckets.length <= 1) return;
    const id = setInterval(() => {
      setIdx((prev) => (prev + 1 < buckets.length ? prev + 1 : 0));
    }, 600);
    return () => clearInterval(id);
  }, [playing, buckets.length]);

  const cur = buckets[idx];
  // every place keeps its row and one scale for the whole period, so bars can be compared while it plays
  const totals: Record<string, number> = {};
  let max = 1;
  for (const b of buckets) for (const [tal, n] of Object.entries(b.by_taluka)) { totals[tal] = (totals[tal] ?? 0) + n; max = Math.max(max, n); }
  const places = Object.keys(totals).sort((a, b) => totals[b] - totals[a]).slice(0, 8);

  return (
    <section>
      <PageHead title="Time-lapse" note="Complaints week by week, for the talukas with the most.">
        <button type="button" onClick={() => setPlaying((p) => !p)} disabled={buckets.length <= 1} className="btn btn-primary">
          <Icon name={playing ? "pause" : "play"} />{playing ? "Pause" : "Play"}
        </button>
      </PageHead>
      {failed && <p role="alert" className="rounded-xl bg-red-tint p-4 font-medium text-[#8f1c13]">The timeline could not be loaded. Open this page again to retry.</p>}
      {!cur ? (
        !failed && <p className="rounded-xl bg-road-tint p-5">No complaints to show yet.</p>
      ) : (
        <div className="sheet p-5 md:p-7">
          <input type="range" aria-label="Week" min={0} max={Math.max(0, buckets.length - 1)} value={idx}
            onChange={(e) => setIdx(Number(e.target.value))} className="w-full" />
          <div className="mt-2 flex flex-wrap items-baseline justify-between gap-x-6">
            <strong className="text-[1.375rem] font-bold">Period: {cur.period}</strong>
            <span>{cur.total} total ({cur.open} open, {cur.resolved} resolved)</span>
          </div>
          <ul className="mt-5 space-y-2.5">
            {places.map((tal) => (
              <li key={tal} title={`${tal}: ${cur.by_taluka[tal] ?? 0}`} className="grid grid-cols-[7rem_1fr_2rem] items-center gap-3">
                <span>{tal}</span>
                <span className="h-3.5"><span className="block h-full rounded-r bg-road transition-[width] duration-300 ease-out" style={{ width: `${((cur.by_taluka[tal] ?? 0) / max) * 100}%` }} /></span>
                <span className="text-right">{cur.by_taluka[tal] ?? 0}</span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}
