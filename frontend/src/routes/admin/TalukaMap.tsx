import { useEffect, useMemo, useState } from "react";
import { ApiError, api, type TalukaDepartment, type TalukaLink, type TalukaMapData } from "../../api/client";
import { RecBadge } from "../../components/Badge";
import { LiveTime } from "../../components/LiveTime";
import { TIES, type TieType } from "../../utils/orbits";
import { sampleDepartment, sampleLink, sampleMap } from "../../utils/sampleMap";
import { SolarSystem } from "./SolarSystem";
import { TalukaPanel, type Picked } from "./TalukaPanel";

const ORBIT = { inner: "Inner orbit", middle: "Middle orbit", outer: "Outer orbit" } as const;
const PART = { involvement: "Other departments took part", shared: "Shared problems", dependency: "Waiting on each other", handoff: "Handed on" } as const;
const KINDS = Object.keys(TIES) as TieType[];
const select = "mt-1 block h-11 min-w-32 rounded-lg border border-white/30 bg-[#15110f] px-3 text-sm text-white [color-scheme:dark]";
const dated = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit", timeZone: "Asia/Kolkata" });

/** All departments around the Taluka Administration: the nearer, the more they work with others. For the Taluka Head
 *  only; the server refuses everybody else. */
export function TalukaMap({ onOpen, version }: { onOpen: (gid: string) => void; version: number }) {
  const [data, setData] = useState<TalukaMapData | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [read, setRead] = useState<Date | null>(null);
  const [taluka, setTaluka] = useState("");
  const [days, setDays] = useState<number | undefined>();
  const [off, setOff] = useState<TieType[]>([]);
  const [choice, setChoice] = useState<"real" | "sample" | null>(null);  // null: the sample only while no record connects two departments
  const [picked, setPicked] = useState<Picked | null>(null);
  const scope = useMemo(() => ({ taluka: taluka || undefined, days }), [taluka, days]);

  useEffect(() => {
    let on = true;
    api.talukaMap(scope).then((d) => { if (on) { setData(d); setErr(null); setRead(new Date()); } }).catch((e) => { if (on) setErr(e instanceof ApiError ? e.message : "The map of departments could not be loaded."); });
    return () => { on = false; };
  }, [scope, version]);
  const made = useMemo(() => data && sampleMap(data), [data]);
  if (err && !data) return <p role="alert" className="rounded-2xl border border-line bg-white p-4 text-sm">{err}</p>;
  if (!data) return <div aria-hidden="true" className="h-[46rem] rounded-2xl bg-[#07070b]" />;
  const sample = (choice ?? (data.links.length ? "real" : "sample")) === "sample";
  const shown = sample ? made! : data;
  return (
    <section aria-label="Departments of the taluka" className="overflow-hidden rounded-2xl border border-line bg-white">
      <div className="on-dark bg-[#07070b] text-[#f6f1ea]">
        <div className="flex flex-wrap items-end justify-between gap-x-10 gap-y-4 px-6 pt-6 pb-4">
          <div>
            <h2 className="text-[1.75rem] leading-tight font-bold text-balance text-white [font-stretch:125%] sm:text-[2.125rem]">How the departments work together</h2>
            <p className="mt-2 max-w-[68ch] text-sm text-[#c9beb2]">The nearer a department stands to the sun, the larger the share of its own work that involves others. This says nothing about how important or how good it is.<RecBadge text={data.label} /></p>
          </div>
          <div className="flex flex-wrap gap-3">
            <label className="text-xs text-[#c9beb2]">Taluka
              <select className={select} value={taluka} onChange={(e) => { setTaluka(e.target.value); setPicked(null); }}>
                <option value="">All my talukas</option>{data.talukas.map((t) => <option key={t}>{t}</option>)}
              </select>
            </label>
            <label className="text-xs text-[#c9beb2]">Period
              <select className={select} value={days ?? data.days} onChange={(e) => { setDays(Number(e.target.value)); setPicked(null); }}>
                {data.windows.map((w) => <option key={w} value={w}>{w} days</option>)}
              </select>
            </label>
          </div>
        </div>
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 px-6 pb-4 text-sm">
          <div role="group" aria-label="What the map shows" className="flex rounded-full border border-white/30 p-1">
            {(["real", "sample"] as const).map((c) => <button key={c} type="button" aria-pressed={sample === (c === "sample")} onClick={() => { setChoice(c); setPicked(null); }}
              className={`min-h-9 rounded-full px-4 font-semibold ${sample === (c === "sample") ? "bg-white text-ink" : "text-white"}`}>{c === "real" ? "Your records" : "Sample data"}</button>)}
          </div>
          {!sample && <LiveTime read={read} failed={!!err} />}
          {sample && <p role="status" className="font-semibold">Sample data: these figures and links are made up. {data.links.length === 0 && "Your records do not connect any departments yet."}</p>}
        </div>
        <SolarSystem data={shown} off={off} picked={picked} onPick={setPicked} />
        <div className="grid gap-x-10 gap-y-4 border-t border-white/12 px-6 py-5 text-xs text-[#c9beb2] lg:grid-cols-[1fr_auto]">
          <div>
            <p className="mb-2">Links between departments. Press a kind to hide or show it; the number is how often it is recorded.</p>
            <div className="flex flex-wrap gap-2">
              {KINDS.map((k) => {
                const count = shown.links.filter((l) => l.type === k).length, hidden = off.includes(k);
                return (
                  <button key={k} type="button" aria-pressed={!hidden} onClick={() => setOff((o) => (hidden ? o.filter((x) => x !== k) : [...o, k]))}
                    className={`flex min-h-10 items-center gap-2 rounded-full border px-3 ${hidden ? "border-white/15 text-[#94897d] line-through" : "border-white/35 text-white hover:border-white/70"}`}>
                    <svg width={32} height={8} aria-hidden="true"><path d="M2 4H30" stroke={TIES[k].color} strokeWidth={3} strokeDasharray={TIES[k].dash && (k === "history" ? "1 6" : "7 5")} strokeLinecap="round" /></svg>
                    <span>{TIES[k].sign} {TIES[k].name} ({count})</span>
                  </button>
                );
              })}
            </div>
          </div>
          <ul className="space-y-0.5">
            <li>Inner orbit: {data.limits.inner} to 100 points</li>
            <li>Middle orbit: {data.limits.middle} to under {data.limits.inner} points</li>
            <li>Outer orbit: under {data.limits.middle}, or too few records for points</li>
            <li>Size: active grievances. The look only tells planets apart.</li>
          </ul>
        </div>
      </div>

      <div className="space-y-3 p-4 text-sm">
        <p className="text-soft">
          {sample ? "Sample data, not your records." : data.updated_at ? `Last recorded activity: ${dated(data.updated_at)}.` : "Nothing is recorded in this period yet."}
          {!sample && data.left_out > 0 && ` ${data.left_out} confidential ${data.left_out === 1 ? "case is" : "cases are"} left out.`}
          {!sample && data.links.length === 0 && " No records connect two departments in this period."}
          {err && <span role="alert" className="ml-1 font-medium text-red-600">Could not refresh: {err}</span>}
        </p>
        <details>
          <summary className="cursor-pointer font-semibold">The same as a table, with the points of every department</summary>
          <div className="scroll-x mt-3 overflow-x-auto">
            <table className="w-full min-w-[46rem] text-left text-xs">
              <thead><tr className="border-b border-line text-soft">{["Department", "Orbit", "Points", ...Object.entries(PART).map(([k, v]) => `${v} (${Math.round(data.weights[k as keyof typeof PART] * 100)}%)`), "Links"].map((h) => <th key={h} className="py-2 pr-4 font-medium">{h}</th>)}</tr></thead>
              <tbody>{[...shown.departments].sort((a, b) => (b.score ?? -1) - (a.score ?? -1)).map((d) => <Row key={d.department_id} d={d} links={shown.links} pick={() => setPicked({ kind: "department", id: d.department_id })} />)}</tbody>
            </table>
          </div>
        </details>
      </div>
      {picked && <TalukaPanel key={`${sample}${picked.id}`} sample={sample ? { department: (id) => sampleDepartment(shown, id), link: (id) => sampleLink(shown, id) } : undefined} picked={picked} scope={scope} version={version} onPick={setPicked} onClose={() => setPicked(null)} onOpen={onOpen} />}
    </section>
  );
}

function Row({ d, links, pick }: { d: TalukaDepartment; links: TalukaLink[]; pick: () => void }) {
  return (
    <tr className="border-b border-line last:border-0">
      <td className="py-2 pr-4"><button type="button" className="link text-left" onClick={pick}>{d.name}</button></td>
      <td className="py-2 pr-4">{ORBIT[d.orbit].split(" ")[0]}</td>
      <td className="py-2 pr-4 font-semibold">{d.score ?? <span className="font-normal text-soft">{d.incidents} of {d.needed} incidents needed</span>}</td>
      {(Object.keys(PART) as (keyof typeof PART)[]).map((k) => <td key={k} className="py-2 pr-4">{d.factors[k].points} <span className="text-soft">({d.factors[k].count} of {d.factors[k].of})</span></td>)}
      <td className="py-2">{links.filter((l) => l.a === d.department_id || l.b === d.department_id).length}</td>
    </tr>
  );
}
