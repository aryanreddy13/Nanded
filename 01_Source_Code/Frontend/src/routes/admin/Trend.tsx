import { useState } from "react";

export interface TrendPoint { day: string; value: number | null }
const W = 560, H = 190, L = 34, R = 10, TOP = 12, B = 26;
const label = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString("en-IN", { day: "numeric", month: "short", timeZone: "UTC" });

/** One measure per day as a line or as bars, with the value under the pointer. A day without a value leaves a gap. */
export function Trend({ title, points, kind, max }: { title: string; points: TrendPoint[]; kind: "line" | "bar"; max?: number }) {
  const [at, setAt] = useState<number | null>(null);
  const top = max ?? Math.max(4, Math.ceil(Math.max(0, ...points.map((p) => p.value ?? 0)) / 4) * 4);
  const step = (W - L - R) / Math.max(1, points.length), x = (i: number) => L + step * (i + 0.5), y = (v: number) => TOP + (H - TOP - B) * (1 - v / top);
  const runs: string[] = [];
  let on = false;
  points.forEach((p, i) => {
    if (p.value === null) { on = false; return; }
    if (on) runs[runs.length - 1] += ` L${x(i)} ${y(p.value)}`; else runs.push(`M${x(i)} ${y(p.value)}`);
    on = true;
  });
  const shown = at === null ? null : points[at];
  const move = (e: React.PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    setAt(Math.min(points.length - 1, Math.max(0, Math.floor((((e.clientX - box.left) / box.width) * W - L) / step))));
  };
  return (
    <figure className="sheet min-w-0 p-5">
      <figcaption className="mb-2 flex flex-wrap items-baseline justify-between gap-x-4">
        <span className="font-bold">{title}</span>
        <span className="text-xs text-soft" aria-live="polite">{shown ? `${label(shown.day)}: ${shown.value ?? "no figure"}` : "Point at a day for its figure"}</span>
      </figcaption>
      <svg viewBox={`0 0 ${W} ${H}`} className="block w-full" role="img" aria-label={`${title}, ${points.length} days`} onPointerMove={move} onPointerLeave={() => setAt(null)}>
        {[0, 0.5, 1].map((f) => (
          <g key={f}><line x1={L} x2={W - R} y1={y(top * f)} y2={y(top * f)} stroke="#d5ddd8" strokeWidth={1} /><text x={L - 7} y={y(top * f) + 4} textAnchor="end" fontSize={12} fill="#475a52">{Math.round(top * f)}</text></g>
        ))}
        {[0, Math.floor((points.length - 1) / 2), points.length - 1].filter((i, k, all) => i >= 0 && all.indexOf(i) === k).map((i, k, all) => (
          <text key={i} x={x(i)} y={H - 7} textAnchor={k === 0 ? "start" : k === all.length - 1 ? "end" : "middle"} fontSize={12} fill="#475a52">{label(points[i].day)}</text>
        ))}
        {at !== null && <line x1={x(at)} x2={x(at)} y1={TOP} y2={H - B} stroke="#475a52" strokeWidth={1} />}
        {kind === "bar"
          ? points.map((p, i) => !!p.value && <rect key={p.day} x={x(i) - Math.min(11, step / 2 - 1)} width={Math.max(1.5, Math.min(22, step - 2))} y={y(p.value)} height={H - B - y(p.value)} rx={Math.min(3, step / 4)} fill="#c4281c" />)
          : <>
            {runs.map((d) => <path key={d} d={d} fill="none" stroke="#0a5c43" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />)}
            {points.map((p, i) => p.value !== null && (at === i || (points[i - 1]?.value ?? null) === null && (points[i + 1]?.value ?? null) === null) && <circle key={p.day} cx={x(i)} cy={y(p.value)} r={4.5} fill="#0a5c43" stroke="#ffffff" strokeWidth={2} />)}
          </>}
      </svg>
      <details className="mt-2 text-xs">
        <summary className="cursor-pointer text-soft">As a table</summary>
        <div className="mt-2 max-h-48 overflow-y-auto"><table className="w-full"><tbody>
          {points.filter((p) => p.value).map((p) => <tr key={p.day} className="border-b border-line last:border-0"><td className="py-1">{label(p.day)}</td><td className="py-1 text-right font-semibold">{p.value}</td></tr>)}
        </tbody></table></div>
      </details>
    </figure>
  );
}
