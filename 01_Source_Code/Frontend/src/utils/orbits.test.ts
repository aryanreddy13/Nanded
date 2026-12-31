import { LABEL_W, LINE_H, LOOKS, arcs, box, lines, onArc, place, radius, ringPoint, viewer, type Orbit, type V3 } from "./orbits";

const NAME = "District Grievance Coordination Cell";
const make = (inner: number, middle: number, outer: number) =>
  ([["inner", inner], ["middle", middle], ["outer", outer]] as [Orbit, number][]).flatMap(([orbit, c]) => Array.from({ length: c }, (_, i) => ({ id: `${orbit}${String(i).padStart(2, "0")}`, name: NAME, orbit, size: i % 7 })));
const size = (v: V3) => Math.hypot(...v);

test.each([[0, 0, 20], [0, 0, 28], [28, 0, 0], [0, 28, 0], [3, 7, 18], [1, 1, 1], [10, 9, 9], [0, 0, 40], [0, 0, 0]])("nobody overlaps or is left out as the map opens: %i inner, %i middle, %i outer", (a, b, c) => {
  const { placed, width, height, sunR } = place(make(a, b, c));
  expect(placed).toHaveLength(a + b + c);
  const all = placed.map(box);
  for (const [i, p] of all.entries()) {
    expect(p.l).toBeGreaterThanOrEqual(0); expect(p.t).toBeGreaterThanOrEqual(0); expect(p.r).toBeLessThanOrEqual(width); expect(p.b).toBeLessThanOrEqual(height);
    expect(size(placed[i].at)).toBeGreaterThan(sunR + placed[i].r);
    for (const q of all.slice(i + 1)) expect(p.l < q.r - 1 && q.l < p.r - 1 && p.t < q.b - 1 && q.t < p.b - 1).toBe(false);
  }
});

test("twenty departments fit the width of an ordinary screen, with free sky between them", () => {
  for (const [a, b, c] of [[0, 0, 20], [2, 6, 12]]) { const p = place(make(a, b, c)); expect(p.width).toBeLessThanOrEqual(1160)  /* drawn a little smaller on 1110 */; expect(p.height).toBeLessThanOrEqual(1600);
    for (const q of p.placed) for (const o of p.placed) if (q !== o) expect(Math.hypot(q.x - o.x, q.y - o.y)).toBeGreaterThan(180); }
});

test("the orbits use all three axes, not one plane", () => {
  const { placed, rings } = place(make(0, 0, 20));
  for (const axis of [0, 1, 2]) expect(Math.max(...placed.map((p) => p.at[axis])) - Math.min(...placed.map((p) => p.at[axis]))).toBeGreaterThan(400);
  const normal = rings.map(({ u, v }) => [u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2], u[0] * v[1] - u[1] * v[0]] as V3);
  const angle = (p: V3, q: V3) => (Math.acos(Math.min(1, Math.abs(p[0] * q[0] + p[1] * q[1] + p[2] * q[2]) / (size(p) * size(q)))) * 180) / Math.PI;
  const angles = normal.flatMap((p, i) => normal.slice(i + 1).map((q) => angle(p, q)));
  expect(Math.max(...angles)).toBeGreaterThan(80);  // one stands upright on another
  expect(angles.some((x) => x > 25 && x < 65)).toBe(true);  // and some lie diagonally
  expect(new Set(placed.map((p) => p.ring)).size).toBeGreaterThanOrEqual(5);
  expect(placed.some((p) => p.at[2] > 150) && placed.some((p) => p.at[2] < -150)).toBe(true);  // before and behind the sun
});

test("a higher orbit is always nearer to the sun, and every planet stands on its line", () => {
  const { placed, rings } = place(make(3, 6, 11));
  const far = (o: Orbit) => placed.filter((p) => p.body.orbit === o).map((p) => p.far);
  expect(Math.max(...far("inner"))).toBeLessThan(Math.min(...far("middle")));
  expect(Math.max(...far("middle"))).toBeLessThan(Math.min(...far("outer")));
  expect([...new Set(rings.map((r) => r.orbit))].sort()).toEqual(["inner", "middle", "outer"]);
  for (const p of placed) {
    const line = Array.from({ length: 720 }, (_, i) => ringPoint(rings[p.ring], (i * Math.PI) / 360));
    expect(Math.min(...line.map((q) => Math.hypot(q[0] - p.at[0], q[1] - p.at[1], q[2] - p.at[2])))).toBeLessThan(4);
  }
});

test("the picture fills a wider screen, and what is nearer looks larger", () => {
  expect(place(make(0, 0, 20), 1500).width).toBe(1500);
  const see = viewer(place(make(0, 0, 3)));
  expect(see([0, 0, 200]).s).toBeGreaterThan(see([0, 0, -200]).s);
  const turned = viewer(place(make(0, 0, 3)), Math.PI / 2)([0, 0, 200]);
  expect(turned.x).toBeGreaterThan(see([0, 0, 0]).x + 150);  // a quarter turn brings the front to the side
});

test("a planet and its name have the room they are drawn in", () => {
  const [p] = place(make(1, 0, 0)).placed, b = box(p);
  expect(b.r - b.l).toBe(LABEL_W);
  expect(b.b - b.t).toBeGreaterThanOrEqual(p.shown * 2 + LINE_H * lines(NAME).length);
});

test("a planet grows with its active grievances, but never without end", () => {
  expect(radius(0)).toBeLessThan(radius(1)); expect(radius(1)).toBeLessThan(radius(5));
  expect(radius(5000)).toBe(radius(1000));
});

test("the first twenty departments all look different", () => {
  expect(new Set(LOOKS.map((l) => JSON.stringify(l))).size).toBeGreaterThanOrEqual(20);
});

test("links go around the sun; their signs cover neither each other nor a name", () => {
  const sky = place(make(2, 6, 12)), ids = sky.placed.map((p) => p.body.id);
  const ties = [[0, 1], [0, 2], [1, 3], [1, 4], [2, 5], [3, 9], [4, 12], [6, 7], [0, 15], [5, 18], [2, 11], [0, 1]].map(([a, b], i) => ({ id: `t${i}`, a: ids[a], b: ids[b], weight: 1 + (i % 5), from: null, to: null, both_ways: false }));
  const all = arcs(sky, [...ties, { ...ties[0], id: "gone", a: "nobody" }]), see = viewer(sky);
  expect(all).toHaveLength(12);
  const signs = all.map((c) => see(onArc(c, c.t)));
  for (const c of all) for (let i = 0; i <= 20; i++) expect(size(onArc(c, i / 20))).toBeGreaterThan(sky.sunR);
  for (const [i, p] of signs.entries()) {
    for (const q of signs.slice(i + 1)) expect(Math.abs(p.x - q.x) < 34 && Math.abs(p.y - q.y) < 22).toBe(false);
    for (const b of sky.placed.map(box)) expect(p.x + 15 > b.l + 14 && p.x - 15 < b.r - 14 && p.y + 9 > b.t && p.y - 9 < b.b).toBe(false);
  }
});
