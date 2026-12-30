import { useMemo, useState } from "react";
import type { TalukaDepartment, TalukaLink, TalukaMapData } from "../../api/client";
import { SpaceView, type PlanetView, type TieView } from "../../components/SpaceView";
import { TIES, arcs, lines, place, type TieType } from "../../utils/orbits";
import type { Picked } from "./TalukaPanel";

const ORBIT = { inner: "inner orbit", middle: "middle orbit", outer: "outer orbit" } as const;

/** All departments as planets around the Taluka Administration, and the links between them. */
export function SolarSystem({ data, off, picked, onPick }: { data: TalukaMapData; off: TieType[]; picked: Picked | null; onPick: (p: Picked) => void }) {
  const [room, setRoom] = useState(0);
  const map = useMemo(() => place(data.departments.map((d) => ({ ...d, id: d.department_id, size: d.active_cases })), room), [data, room]);
  const links = useMemo(() => arcs(map, data.links.filter((l) => !off.includes(l.type))), [map, data, off]);
  const near = picked && new Set(picked.kind === "department" ? [picked.id, ...data.links.filter((l) => l.a === picked.id || l.b === picked.id).flatMap((l) => [l.a, l.b])]
    : data.links.find((l) => l.id === picked.id)?.departments ?? []);
  const lit = (l: TalukaLink) => !picked || (picked.kind === "link" ? l.id === picked.id : l.a === picked.id || l.b === picked.id);
  const name = (id: string) => data.departments.find((d) => d.department_id === id)?.name ?? id;
  const facts = (d: TalukaDepartment) => [d.score !== null && `${d.score} points`, d.active_cases > 0 && `${d.active_cases} active`].filter(Boolean).join(", ");
  const planets = new Map(data.departments.map((d, i): [string, PlanetView] => [d.department_id, {
    look: i, testId: `planet-${d.department_id}`, picked: picked?.id === d.department_id, dim: !!near && !near.has(d.department_id), onPick: () => onPick({ kind: "department", id: d.department_id }), rows: lines(d.name).length + 1,
    label: `${d.name}: ${d.score === null ? "too few records for a score" : `connectivity ${d.score} of 100, ${ORBIT[d.orbit]}`}, ${d.active_cases} active grievances`,
    text: <>{lines(d.name).map((w, n) => <span key={w + n} className="block">{w}</span>)}{facts(d) && <span className="block text-[0.8125rem] font-normal text-[#ffd9a0]">{facts(d)}</span>}</>,
  }]));
  const ties = links.map((arc): TieView => {
    const l = arc.tie, kind = TIES[l.type];
    return { arc, color: kind.color, line: kind.line, dash: kind.dash, testId: `link-${l.id}`, sign: `${kind.sign}${l.count}`, dim: !lit(l), onPick: () => onPick({ kind: "link", id: l.id }),
      label: `${kind.name}: ${name(l.a)} and ${name(l.b)}, ${l.count} recorded${l.from && l.to ? `, from ${name(l.from)} to ${name(l.to)}` : ""}` };
  });
  return <SpaceView map={map} room={room} onRoom={setRoom} planets={planets} ties={ties} zoomable focus={picked?.kind === "department" ? picked.id : null}
    label={`Map of ${data.departments.length} departments`} caption="The sun is the Taluka Administration." />;
}
