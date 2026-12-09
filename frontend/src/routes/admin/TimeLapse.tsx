import { useEffect, useState } from "react";
import { api, type TimelineBucket } from "../../api/client";

export function TimeLapse() {
  const [buckets, setBuckets] = useState<TimelineBucket[]>([]);
  const [idx, setIdx] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    api.timeline("week").then((b) => {
      setBuckets(b);
      setIdx(0);
    }).catch(() => {});
  }, []);

  useEffect(() => {
    if (!playing || buckets.length <= 1) return;
    const id = setInterval(() => {
      setIdx((prev) => (prev + 1 < buckets.length ? prev + 1 : 0));
    }, 600);
    return () => clearInterval(id);
  }, [playing, buckets.length]);

  const cur = buckets[idx];
  return (
    <div className="rounded border bg-white p-3 text-sm">
      <div className="mb-2 flex items-center justify-between">
        <h2 className="font-semibold">History Time-Lapse</h2>
        <button type="button" onClick={() => setPlaying((p) => !p)} disabled={buckets.length <= 1}
          className="rounded border bg-slate-50 px-2.5 py-1 text-xs">
          {playing ? "Pause" : "Play"}
        </button>
      </div>
      {!cur ? (
        <p className="text-xs text-slate-500">No timeline data.</p>
      ) : (
        <div className="space-y-2 text-xs">
          <input type="range" min={0} max={Math.max(0, buckets.length - 1)} value={idx}
            onChange={(e) => setIdx(Number(e.target.value))} className="w-full" />
          <div className="flex justify-between font-medium">
            <span>Period: {cur.period}</span>
            <span>{cur.total} total ({cur.open} open, {cur.resolved} resolved)</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {Object.entries(cur.by_taluka).slice(0, 8).map(([tal, cnt]) => (
              <span key={tal} className="rounded border px-1.5 py-0.5">{tal}: {cnt}</span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
