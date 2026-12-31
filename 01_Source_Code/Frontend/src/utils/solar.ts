import { LOOKS, arcs, place, type Arc, type Body, type Frame, type Tie } from "./orbits";

/** Where the solar system of one case puts everything: the case is the sun, every department a planet, every dependency an
 *  arrow. Only a picture of what the server decided; shown to a supervisor on the website, in the same space of
 *  three axes as the map of all departments. */
export interface SolarTask { number: number; status: string; primary: boolean; after: number[]; name: string; department_id?: string }
export interface Needs extends Tie { met: boolean }

const PANEL: Frame = { w: 540, h: 440, sun: 40, reach: { inner: [96, 118], middle: [148, 176], outer: [200, 236] } };
const PHONE: Frame = { w: 370, h: 430, sun: 34, reach: { inner: [82, 100], middle: [122, 144], outer: [166, 190] } };

/** How many steps come before each task; the server refuses circles, and one could not hang this either. */
export function waves(tasks: SolarTask[]): Map<number, number> {
  const out = new Map(tasks.map((t) => [t.number, 0]));
  for (let i = 0; i < tasks.length; i++)
    for (const t of tasks) out.set(t.number, Math.min(tasks.length, Math.max(0, ...t.after.map((a) => (out.get(a) ?? -1) + 1))));
  return out;
}

/** The main department stands on the inner orbit, work that can begin at once on the middle one, what waits for it outside. */
export function caseSky<X extends SolarTask>(tasks: X[], want = 0, phone = false) {
  const wave = waves(tasks), known = new Map(tasks.map((t) => [t.number, t]));
  const sky = place(tasks.map((t): Body & { task: X } => ({ id: String(t.number), name: t.name, size: 0, r: (t.primary ? 34 : 27) * (phone ? 0.85 : 1), task: t,
    orbit: t.primary ? "inner" : wave.get(t.number) ? "outer" : "middle" })), want, phone ? PHONE : PANEL);
  const needs = tasks.flatMap((t) => t.after.filter((a) => known.has(a)).map((a): Needs => ({ id: `${a}-${t.number}`, a: String(a), b: String(t.number), from: String(a), to: String(t.number), both_ways: false, weight: 2,
    met: known.get(a)!.status === "COMPLETED" })));
  return { ...sky, ties: arcs(sky, needs) as Arc<Needs>[] };
}
export const needColor = (met: boolean) => (met ? "#5fd39b" : "#ffc526");

/** Which planet a department is: the same as on the map of all departments, which counts them from the first. */
export const planetOf = (department_id: string | undefined, number = 1) => ((Number(department_id?.match(/(\d{1,2})$/)?.[1] ?? number) || 1) - 1) % LOOKS.length;

/** Colour and sign of every state; the sign and the words beside it carry the meaning without the colour. */
export const LOOK: Record<string, { fill: string; ink: string; sign: string; dashed?: boolean }> = {
  PENDING: { fill: "#063b2c", ink: "#ffffff", sign: "?", dashed: true },
  READY: { fill: "#ffffff", ink: "#10231c", sign: "GO" },
  IN_PROGRESS: { fill: "#9fd0ff", ink: "#10231c", sign: "…" },
  BLOCKED: { fill: "#5f7a6f", ink: "#ffffff", sign: "II", dashed: true },
  COMPLETED: { fill: "#5fd39b", ink: "#063b2c", sign: "✓" },
  ESCALATED: { fill: "#ff8a7d", ink: "#10231c", sign: "!" },
};
