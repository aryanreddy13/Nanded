import { useMemo, useState } from "react";
import type { Lang } from "../api/client";
import { t, type Key } from "../i18n";
import { lines } from "../utils/orbits";
import { LOOK, caseSky, needColor, planetOf, type SolarTask } from "../utils/solar";
import { SpaceView, type PlanetView } from "./SpaceView";

export interface SolarItem extends SolarTask { waiting: string[] }

/** The case as a sun and its departments as planets; an arrow leads from a task to the one that waits for it. The list
 *  below the picture says the same in words, so nothing depends on seeing it. */
export function SolarSystem({ items, caseId, lang, picked, onPick }: {
  items: SolarItem[]; caseId: string; lang: Lang; picked?: number | null; onPick?: (n: number) => void;
}) {
  const [room, setRoom] = useState(0);
  const same = JSON.stringify(items);
  const sky = useMemo(() => caseSky(items, room), [same, room]);  // eslint-disable-line react-hooks/exhaustive-deps
  const state = (s: string) => t(lang, `task_${s}` as Key) ?? s;
  const planets = new Map(items.map((p): [string, PlanetView] => {
    const mark = LOOK[p.status] ?? LOOK.READY;
    return [String(p.number), { look: planetOf(p.department_id, p.number), testId: `planet-${p.number}`, picked: picked === p.number, alarm: p.status === "ESCALATED", onPick: onPick && (() => onPick(p.number)), rows: lines(p.name).length + 1,
      badge: <span className="grid size-7 place-items-center rounded-full text-[0.8125rem] font-bold shadow-[0_0_0_2px_#07070b]" style={{ background: mark.fill, color: mark.ink }}>{p.number}</span>,
      text: <>{lines(p.name).map((w, i) => <span key={w + i} className="block">{w}</span>)}<span className="block text-[0.8125rem] font-normal text-[#ffd9a0]">{state(p.status)}</span></> }];
  }));
  return (
    <div className="overflow-hidden rounded-2xl bg-[#07070b]">
      <SpaceView map={sky} room={room} onRoom={setRoom} planets={planets} describe caption={`The sun is case ${caseId}.${sky.ties.length ? " An arrow points to the department that waits." : ""}`}
        ties={sky.ties.map((arc) => ({ arc, color: needColor(arc.tie.met), line: arc.tie.met ? "solid" : "dashed", dash: arc.tie.met ? undefined : "7 5", testId: `arrow-${arc.tie.id}` }))}
        label={`${caseId}. ${items.map((i) => `${i.number} ${i.name}: ${state(i.status)}${i.waiting.length ? `, ${t(lang, "waitsFor")} ${i.waiting.join(", ")}` : ""}`).join(". ")}`} />
    </div>
  );
}

/** The state of a task: sign, colour and words. */
export function TaskState({ status, lang }: { status: string; lang: Lang }) {
  const look = LOOK[status] ?? LOOK.READY;
  return (
    <span className={`inline-flex items-center gap-2 ${status === "ESCALATED" ? "font-semibold text-red-600" : "font-medium"}`}>
      <span aria-hidden="true" className="grid size-6 shrink-0 place-items-center rounded-full text-[0.625rem] font-bold"
        style={{ background: look.fill, color: look.ink, boxShadow: "inset 0 0 0 1px rgb(16 35 28 / 0.35)" }}>{look.sign}</span>
      {t(lang, `task_${status}` as Key) ?? status}
    </span>
  );
}
