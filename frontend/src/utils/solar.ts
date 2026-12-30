/** Where the solar system view puts everything: the case is the sun, every department a planet, every dependency an
 *  arrow. Only a picture of what the server decided; used by the website and the phone app alike. */
export interface SolarTask { number: number; status: string; primary: boolean; after: number[] }
export interface Planet<X extends SolarTask> { task: X; x: number; y: number; r: number }
export interface Link { from: number; to: number; met: boolean; path: string; head: string }

export const SIZE = 400;
export const SUN = 36;
const C = SIZE / 2, INNER = 88, OUTER = 168;
const at = (radius: number, angle: number) => ({ x: C + radius * Math.cos(angle), y: C + radius * Math.sin(angle) });
const n = (v: number) => Math.round(v * 10) / 10;

/** How many steps come before each task; the server refuses circles, and one could not hang this either. */
export function waves(tasks: SolarTask[]): Map<number, number> {
  const out = new Map(tasks.map((t) => [t.number, 0]));
  for (let i = 0; i < tasks.length; i++)
    for (const t of tasks) out.set(t.number, Math.min(tasks.length, Math.max(0, ...t.after.map((a) => (out.get(a) ?? -1) + 1))));
  return out;
}

export function solar<X extends SolarTask>(tasks: X[]): { rings: number[]; planets: Planet<X>[]; links: Link[] } {
  const wave = waves(tasks);
  const order = [...tasks].sort((a, b) => Number(b.primary) - Number(a.primary) || wave.get(a.number)! - wave.get(b.number)! || a.number - b.number);
  const deepest = Math.max(0, ...order.filter((t) => !t.primary).map((t) => wave.get(t.number)!));
  const ring = (t: X) => (t.primary ? INNER : deepest ? INNER + 42 + ((OUTER - INNER - 42) * wave.get(t.number)!) / deepest : (INNER + OUTER) / 2 + 12);
  const planets = order.map((task, i) => ({ task, ...at(ring(task), -Math.PI / 2 + (2 * Math.PI * i) / order.length), r: task.primary ? 27 : 21 }));
  const by = new Map(planets.map((p) => [p.task.number, p]));
  const links = planets.flatMap((to) => to.task.after.filter((a) => by.has(a)).map((a) => {
    const from = by.get(a)!;
    // bend the line around the sun
    let dx = (from.x + to.x) / 2 - C, dy = (from.y + to.y) / 2 - C, d = Math.hypot(dx, dy);
    if (d < 1) { dx = from.y - C; dy = C - from.x; d = Math.hypot(dx, dy) || 1; }
    const far = Math.max(d + 24, 132);
    const cx = C + (dx / d) * far, cy = C + (dy / d) * far;
    const edge = (p: Planet<X>, gap: number) => { const l = Math.hypot(cx - p.x, cy - p.y) || 1; return { x: p.x + ((cx - p.x) / l) * (p.r + gap), y: p.y + ((cy - p.y) / l) * (p.r + gap), ux: (cx - p.x) / l, uy: (cy - p.y) / l }; };
    const s = edge(from, 3), tip = edge(to, 4), base = { x: tip.x + tip.ux * 11, y: tip.y + tip.uy * 11 };
    return {
      from: a, to: to.task.number, met: from.task.status === "COMPLETED",
      path: `M${n(s.x)} ${n(s.y)} Q${n(cx)} ${n(cy)} ${n(base.x)} ${n(base.y)}`,
      head: `${n(tip.x)},${n(tip.y)} ${n(base.x - tip.uy * 6)},${n(base.y + tip.ux * 6)} ${n(base.x + tip.uy * 6)},${n(base.y - tip.ux * 6)}`,
    };
  }));
  return { rings: [...new Set(planets.map((p) => n(ring(p.task))))].sort((a, b) => a - b), planets, links };
}

/** Colour and sign of every state; the sign and the words beside it carry the meaning without the colour. */
export const LOOK: Record<string, { fill: string; ink: string; sign: string; dashed?: boolean }> = {
  PENDING: { fill: "#063b2c", ink: "#ffffff", sign: "?", dashed: true },
  READY: { fill: "#ffffff", ink: "#10231c", sign: "GO" },
  IN_PROGRESS: { fill: "#9fd0ff", ink: "#10231c", sign: "…" },
  BLOCKED: { fill: "#5f7a6f", ink: "#ffffff", sign: "II", dashed: true },
  COMPLETED: { fill: "#5fd39b", ink: "#063b2c", sign: "✓" },
  ESCALATED: { fill: "#ff8a7d", ink: "#10231c", sign: "!" },
};
