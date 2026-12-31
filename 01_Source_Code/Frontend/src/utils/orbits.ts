/** Where the Taluka Head's map puts the departments: Taluka Administration is the sun in the middle, and a department
 *  stands on the inner, middle or outer orbit the server worked out. The orbits lie in different planes, flat, upright and
 *  diagonal, so the map is a space of three axes: x to the right, y up, z towards the reader; one unit is one pixel at the
 *  sun. Only the drawing is decided here; used by website and app. */
export type Orbit = "inner" | "middle" | "outer";
export type V3 = [number, number, number];
/** `size`: active grievances; `r`: a radius of its own instead. */
export interface Body { id: string; name: string; orbit: Orbit; size: number; r?: number }
export interface Tie { id: string; a: string; b: string; weight: number; from: string | null; to: string | null; both_ways: boolean }
/** An orbit line: the points u * a * cos + v * b * sin. */
export interface Ring { orbit: Orbit; u: V3; v: V3; a: number; b: number; wide: number; tall: number }
/** `at` in space; `x`, `y` and `shown` (its radius) as the map opens; `far`: distance to the sun; `ring`: number of its orbit line. */
export interface Placed<X extends Body> { body: X; at: V3; r: number; ring: number; far: number; x: number; y: number; shown: number }
export interface Sky { width: number; height: number; sunR: number; eye: number }
/** A link: a curve from `a` to `b` pulled towards `q`; `t` is where its sign stands. */
export interface Arc<L extends Tie> { tie: L; a: V3; b: V3; q: V3; width: number; t: number }
/** A place in space as it is seen: `s` how much larger than at the sun, `z` how near. */
export type See = (p: V3) => { x: number; y: number; s: number; z: number };

export const LABEL_W = 128, LINE_H = 16;
const ORBITS: Orbit[] = ["inner", "middle", "outer"];
/** The picture before it grows: its sides, the sun, and how far from the sun each orbit reaches. */
/** `tall`: how much the orbits are stretched upwards. */
export interface Frame { w: number; h: number; sun: number; tall?: number; /** Free sky kept around every planet and its name as the map opens. */ gap?: number; reach: Record<Orbit, [number, number]> }
const WHOLE: Frame = { w: 1070, h: 1480, sun: 58, tall: 1.6, gap: 26, reach: { inner: [186, 226], middle: [286, 352], outer: [400, 480] } };
const EDGE = 12, VIEW = (17 * Math.PI) / 180;  // half the angle of sight
const n = (v: number) => Math.round(v * 10) / 10;
const add = (p: V3, q: V3, k = 1): V3 => [p[0] + q[0] * k, p[1] + q[1] * k, p[2] + q[2] * k];
const dot = (p: V3, q: V3) => p[0] * q[0] + p[1] * q[1] + p[2] * q[2];
const unit = (p: V3): V3 => { const l = Math.hypot(...p) || 1; return [p[0] / l, p[1] / l, p[2] / l]; };
const cross = (p: V3, q: V3): V3 => [p[1] * q[2] - p[2] * q[1], p[2] * q[0] - p[0] * q[2], p[0] * q[1] - p[1] * q[0]];

/** A planet grows with its active grievances, up to a limit. */
export const radius = (size: number) => n(17 + 16 * (1 - Math.exp(-Math.max(0, size) / 5)));

/** A name in lines that fit under a planet. "Department" says nothing here and goes; the full name is in the panel. */
export function lines(name: string, max = 17): string[] {
  const out: string[] = [];
  for (const w of name.replace(/\s+Department$/i, "").split(/\s+/)) {
    const last = out[out.length - 1];
    if (last && last.length + 1 + w.length <= max) out[out.length - 1] = `${last} ${w}`;
    else out.push(w);
  }
  return out;
}

const below = (name: string) => 8 + LINE_H * (lines(name).length + 1);  // the name, and a line for points and cases
/** All the room a planet takes as the map opens, with what is written under it. */
export const box = (p: Placed<Body>) => ({ l: p.x - LABEL_W / 2, r: p.x + LABEL_W / 2, t: p.y - p.shown, b: p.y + p.shown + below(p.body.name) });
type Box = ReturnType<typeof box>;
const over = (a: Box, b: Box) => Math.max(0, Math.min(a.r, b.r) - Math.max(a.l, b.l)) * Math.max(0, Math.min(a.b, b.b) - Math.max(a.t, b.t));

/** The reader's eye before the sun. Turning the system by `yaw` and `pitch` shows it from another side. */
export function viewer({ width, height, eye }: Sky, yaw = 0, pitch = 0): See {
  const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
  return ([x, y, z]) => {
    const x1 = x * cy + z * sy, z1 = z * cy - x * sy, y2 = y * cp - z1 * sp, z2 = y * sp + z1 * cp, s = eye / Math.max(eye * 0.2, eye - z2);
    return { x: width / 2 + x1 * s, y: height / 2 - y2 * s, s, z: z2 };
  };
}

/** The planes of the orbits: [direction of a, rough direction of b, length of a, length of b], lengths from 0 to 1. */
const PLANES: [V3, V3, number, number][] = [
  [[1, 0, 0], [0, 0.3, 0.95], 1, 0.6],           // flat, seen a little from above
  [[0, 1, 0], [0.45, 0, 0.9], 0, 0.45],          // upright on it
  [[0.85, 0.5, -0.15], [-0.2, 0.5, 0.85], 0.9, 0.3],   // diagonal, rising
  [[0.85, -0.5, 0.15], [0.2, 0.5, 0.85], 0.9, 0.3],    // diagonal, falling
  [[0.93, 0, 0.36], [0, 1, -0.1], 0.85, 0],      // facing the reader
  [[0.5, 0.75, 0.45], [0.75, -0.2, -0.6], 0.15, 0.75],  // steep
];
export const ringPoint = (r: Ring, w: number): V3 => { const p = add([r.u[0] * r.a * Math.cos(w), r.u[1] * r.a * Math.cos(w), r.u[2] * r.a * Math.cos(w)], r.v, r.b * Math.sin(w)); return [p[0] * r.wide, p[1] * r.tall, p[2]]; };

const TURNS = 60;
function attempt<X extends Body>(bodies: X[], grow: number, want: number, { w: W, h: H, sun: SUN_R, reach: REACH, tall = 1, gap: GAP = 0 }: Frame) {
  const width = Math.max(Math.ceil(W * grow), Math.floor(want)), height = Math.ceil(H * grow), wide = width / (W * grow);
  const sky: Sky = { width, height, sunR: SUN_R, eye: height / 2 / Math.tan(VIEW) }, see = viewer(sky);
  const all = ORBITS.flatMap((orbit) => PLANES.map(([u, w, a, b]): Ring => {
    const [lo, hi] = REACH[orbit], d = unit(u);
    return { orbit, u: d, v: unit(add(w, d, -dot(w, d))), a: (lo + a * (hi - lo)) * grow, b: (lo + b * (hi - lo)) * grow, wide, tall };
  }));
  const sun = { l: width / 2 - SUN_R, r: width / 2 + SUN_R, t: height / 2 - SUN_R, b: height / 2 + SUN_R };
  type Spot = Omit<Placed<X>, "body" | "r" | "shown" | "ring"> & { ring: number; s: number };
  const spots = new Map<Orbit, Spot[]>(ORBITS.map((o) => [o, all.flatMap((r, ring) => (r.orbit !== o ? [] : Array.from({ length: TURNS }, (_, i) => {
    const at = ringPoint(r, ((i + ring * 0.37) / TURNS) * 2 * Math.PI), p = see(at);
    return { at: at.map(n) as V3, ring, far: Math.hypot(at[0] / wide, at[1] / tall, at[2]), x: n(p.x), y: n(p.y), s: p.s };
  })))]));
  const order = [...bodies].sort((p, q) => ORBITS.indexOf(p.orbit) - ORBITS.indexOf(q.orbit) || p.id.localeCompare(q.id));
  const placed: (Placed<X> | undefined)[] = order.map(() => undefined);
  let bad = 0;
  for (let pass = 0; pass < 7; pass++) {  // each planet looks for the best free place again, now that it knows the others
    bad = 0;
    order.forEach((body, k) => {
      const r = body.r ?? radius(body.size), others = placed.filter((p, i): p is Placed<X> => !!p && i !== k), boxes = others.map(box);
      let best: Placed<X> | undefined, least = Infinity, clash = 0;
      for (const { s, ...spot } of spots.get(body.orbit)!) {
        const p = { ...spot, body, r, shown: n(r * s) }, b = box(p);
        const wide = { l: b.l - GAP, r: b.r + GAP, t: b.t - GAP, b: b.b + GAP };  // free sky around every planet and its name
        let hit = boxes.reduce((sum, q) => sum + over(wide, q), 0) + Math.max(0, EDGE - b.l, b.r - width + EDGE, EDGE - b.t, b.b - height + EDGE) * 200;
        if (spot.far < SUN_R + r + 6) hit += 5000;
        const cost = hit + over(b, sun) * 3 + others.filter((q) => q.ring === spot.ring).length * 260
          + others.reduce((sum, q) => sum + 6e7 / (4000 + (q.x - p.x) ** 2 + (q.y - p.y) ** 2), 0);
        if (cost < least) { least = cost; best = p; clash = hit; }
      }
      placed[k] = best; bad += clash;
    });
  }
  const used = new Set(placed.map((p) => p!.ring));
  all.forEach((r, i) => { if (i % PLANES.length === [0, 2, 3][ORBITS.indexOf(r.orbit)] && !placed.some((p) => all[p!.ring].orbit === r.orbit)) used.add(i); });  // an empty orbit is still a line
  const keep = [...used].sort((p, q) => p - q);
  return { ...sky, rings: keep.map((i) => all[i]), placed: (placed as Placed<X>[]).map((p) => ({ ...p, ring: keep.indexOf(p.ring) })), bad };
}

/** The picture grows until no name touches another as the map opens, and fills `want`. */
export function place<X extends Body>(bodies: X[], want = 0, frame = WHOLE): Sky & { rings: Ring[]; placed: Placed<X>[] } {
  let it = attempt(bodies, 1, want, frame);
  for (let i = 1; it.bad > 0 && i < 34; i++) it = attempt(bodies, 1.035 ** (i > 6 ? 2 * i - 6 : i), want, frame);
  const { bad: _, ...sky } = it;
  return sky;
}

export const onArc = ({ a, b, q }: Pick<Arc<Tie>, "a" | "b" | "q">, t: number): V3 => add(add([a[0] * (1 - t) ** 2, a[1] * (1 - t) ** 2, a[2] * (1 - t) ** 2], q, 2 * t * (1 - t)), b, t * t);

/** Links between departments, bent away from the sun and beside each other when a pair has several. */
export function arcs<X extends Body, L extends Tie>(sky: Sky & { placed: Placed<X>[] }, ties: L[]): Arc<L>[] {
  const by = new Map(sky.placed.map((p) => [p.body.id, p])), see = viewer(sky), boxes = sky.placed.map(box), signs: { x: number; y: number }[] = [], pairs = new Map<string, number>();
  return ties.filter((t) => by.has(t.a) && by.has(t.b)).map((tie) => {
    const A = by.get(tie.a)!, B = by.get(tie.b)!, chord = add(B.at, A.at, -1), long = Math.hypot(...chord), mid = add(A.at, chord, 0.5), dir = unit(chord);
    const pair = [tie.a, tie.b].sort().join("~"), k = pairs.get(pair) ?? 0;
    pairs.set(pair, k + 1);
    let out = add(mid, dir, -dot(mid, dir));  // away from the sun, across the line
    out = Math.hypot(...out) > 12 ? unit(out) : unit(cross(dir, Math.abs(dir[1]) < 0.8 ? [0, 1, 0] : [1, 0, 0]));
    const side = cross(dir, out), end = (id: string) => tie.to !== null && (tie.to === id || tie.both_ways);
    let best: Arc<L> | undefined, least = Infinity;
    for (const pull of [0.3, 0.5, 0.75, 1.05, 1.4]) for (const sway of [0, 0.35, -0.35, 0.7, -0.7]) {
      const q = add(add(mid, out, pull * long), side, sway * long + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * 70);
      const from = (p: Placed<X>, gap: number) => add(p.at, unit(add(q, p.at, -1)), p.r + gap);
      const arc = { tie, a: from(A, end(tie.a) ? 14 : 2), b: from(B, end(tie.b) ? 14 : 2), q, width: tie.weight >= 10 ? 2.1 : tie.weight >= 5 ? 1.7 : tie.weight >= 2 ? 1.25 : 0.95, t: 0.5 };
      let cost = pull * 6 + Math.abs(sway) * 5;
      for (let i = 1; i < 20; i++) {
        const v = onArc(arc, i / 20), p = see(v);
        if (Math.hypot(...v) < sky.sunR + 14) cost += 60;
        if (p.x < 10 || p.y < 10 || p.x > sky.width - 10 || p.y > sky.height - 10) cost += 12;
        cost += sky.placed.filter((o) => o !== A && o !== B && Math.hypot(v[0] - o.at[0], v[1] - o.at[1], v[2] - o.at[2]) < o.r + 8).length * 8;
      }
      for (const t of [0.5, 0.44, 0.56, 0.38, 0.62, 0.32, 0.68, 0.26, 0.74, 0.2, 0.8]) {  // the sign: where no other sign, planet or name is
        const p = see(onArc(arc, t));
        const c = cost + Math.abs(t - 0.5) * 4 + signs.filter((s) => Math.abs(s.x - p.x) < 38 && Math.abs(s.y - p.y) < 26).length * 40
          + boxes.filter((b) => p.x > b.l - 6 && p.x < b.r + 6 && p.y > b.t - 13 && p.y < b.b + 12).length * 40;
        const lit = Math.hypot(p.x - sky.width / 2, p.y - sky.height / 2) < sky.sunR + 16 ? 12 : 0;  // hard to read before the sun
        if (c + lit < least) { least = c + lit; best = { ...arc, t }; }
      }
    }
    signs.push(see(onArc(best!, best!.t)));
    return best!;
  });
}

/** A link as it is seen from somewhere: the curve, its arrow heads and the place of its sign. */
export function drawn(arc: Arc<Tie>, see: See): { path: string; heads: string[]; sign: { x: number; y: number; z: number } } {
  const a = see(arc.a), b = see(arc.b), q = see(arc.q), { tie } = arc, size = 5 + arc.width;
  const head = (p: { x: number; y: number }) => {
    const l = Math.hypot(p.x - q.x, p.y - q.y) || 1, ux = (p.x - q.x) / l, uy = (p.y - q.y) / l;
    return `${n(p.x + ux * 11)},${n(p.y + uy * 11)} ${n(p.x - uy * size)},${n(p.y + ux * size)} ${n(p.x + uy * size)},${n(p.y - ux * size)}`;
  };
  const end = (id: string) => tie.to !== null && (tie.to === id || tie.both_ways);
  return { path: `M${n(a.x)} ${n(a.y)} Q${n(q.x)} ${n(q.y)} ${n(b.x)} ${n(b.y)}`, heads: [end(tie.a) && head(a), end(tie.b) && head(b)].filter((h): h is string => !!h), sign: see(onArc(arc, arc.t)) };
}

/** What a planet is made of, so that departments can be told apart. It means nothing else; the name carries the meaning. */
export interface Look { kind: "rock" | "earth" | "gas" | "ice" | "crack"; a: string; b: string; c: string; ring?: string }
export const LOOKS: Look[] = [
  { kind: "gas", a: "#e9d3b0", b: "#b5713f", c: "#f6ead6" },
  { kind: "earth", a: "#123a63", b: "#4d6b35", c: "#a58a5a" },
  { kind: "rock", a: "#7c3416", b: "#c8693a", c: "#e6a878" },
  { kind: "gas", a: "#e6cd98", b: "#b8935a", c: "#f3e4bf", ring: "#d9c08c" },
  { kind: "ice", a: "#7fb4bf", b: "#a9d3d8", c: "#d4ecee" },
  { kind: "rock", a: "#5c5650", b: "#9a9289", c: "#cfc8bd" },
  { kind: "ice", a: "#2456a6", b: "#4a86d4", c: "#a9cdf2" },
  { kind: "crack", a: "#ded3bd", b: "#c4b395", c: "#8a4f2c" },
  { kind: "gas", a: "#c98a45", b: "#8a4a22", c: "#eec07f" },
  { kind: "rock", a: "#a67c3d", b: "#dcb45f", c: "#f4e0a0" },
  { kind: "earth", a: "#0f4f55", b: "#6f7f4a", c: "#c2ad7c" },
  { kind: "gas", a: "#8fa7b8", b: "#5b7486", c: "#cfdbe2", ring: "#a8b6bf" },
  { kind: "crack", a: "#3a2a24", b: "#57392c", c: "#f0762b" },
  { kind: "ice", a: "#c2925a", b: "#dcb27c", c: "#f0d6ab" },
  { kind: "rock", a: "#3d4650", b: "#6d7a86", c: "#a9b4bd" },
  { kind: "gas", a: "#d8a79a", b: "#9c5a50", c: "#f0d3c8" },
  { kind: "earth", a: "#5b2f1d", b: "#a8683c", c: "#d8b184" },
  { kind: "ice", a: "#4f8f86", b: "#7cb8a8", c: "#c4e4d6" },
  { kind: "gas", a: "#efe3cb", b: "#a99775", c: "#fff7e6", ring: "#c9b48f" },
  { kind: "crack", a: "#a9bfca", b: "#87a2b0", c: "#4b6474" },
];
export const look = (i: number) => LOOKS[((i % LOOKS.length) + LOOKS.length) % LOOKS.length];

/** Kinds of link. The sign on the line and the way it is drawn say it without the colour. */
export const TIES = {
  dependency: { name: "Waits for the other's work", sign: "→", color: "#ffc526", dash: undefined, line: "solid" },
  joint: { name: "Work on the same case", sign: "+", color: "#2fc48d", dash: "11 7", line: "dashed" },
  shared: { name: "Shared problem", sign: "≈", color: "#ff7a5c", dash: "11 7", line: "dashed" },
  handoff: { name: "Repeated hand-offs", sign: "⇄", color: "#6db1ff", dash: "11 7", line: "dashed" },
  resource: { name: "Infrastructure, inspections", sign: "#", color: "#f29be8", dash: "11 7", line: "dashed" },
  history: { name: "Possible, from past cases", sign: "?", color: "#d5ddd8", dash: "1 8", line: "dotted" },
} as const;
export type TieType = keyof typeof TIES;
