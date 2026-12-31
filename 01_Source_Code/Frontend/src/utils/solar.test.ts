import { box, LOOKS } from "./orbits";
import { caseSky, planetOf, waves, type SolarTask } from "./solar";

const task = (number: number, after: number[] = [], more: Partial<SolarTask> = {}): SolarTask => ({ number, status: "READY", primary: number === 1, after, name: "Disaster Management Cell", ...more });
const burst = [task(1, [], { status: "COMPLETED" }), task(2), task(3, [1], { status: "BLOCKED" })];

test("each task comes after everything it waits for", () => {
  expect([...waves([task(1), task(2), task(3, [1, 2]), task(4, [3])]).entries()]).toEqual([[1, 0], [2, 0], [3, 1], [4, 2]]);
});

test("a circle in the data cannot hang the picture", () => {
  expect(caseSky([task(1, [2]), task(2, [1])]).placed).toHaveLength(2);
});

test("the main department is nearest to the sun, later work further out, and an arrow is met once its task is done", () => {
  const { placed, ties } = caseSky(burst), far = Object.fromEntries(placed.map((p) => [p.body.id, p.far]));
  expect(far["1"]).toBeLessThan(far["2"]); expect(far["2"]).toBeLessThan(far["3"]);
  expect(ties.map((a) => [a.tie.a, a.tie.b, a.tie.met])).toEqual([["1", "3", true]]);
  expect(Math.max(...placed.map((p) => Math.abs(p.at[2])))).toBeGreaterThan(20);  // in space, not on a sheet
});

test.each([1, 2, 3, 5, 8, 11])("%i planets stay inside the picture and no name touches another", (count) => {
  for (const chain of [false, true]) for (const phone of [false, true]) {
    const { placed, width, height, sunR } = caseSky(Array.from({ length: count }, (_, i) => task(i + 1, chain && i ? [i] : [])), 0, phone);
    expect(placed).toHaveLength(count);
    if (count < 4) expect(width).toBeLessThanOrEqual(phone ? 420 : 560);
    const all = placed.map(box);
    all.forEach((p, i) => {
      expect(Math.min(p.l, p.t, width - p.r, height - p.b)).toBeGreaterThanOrEqual(0);
      expect(placed[i].far).toBeGreaterThan(sunR + placed[i].r);
      for (const q of all.slice(i + 1)) expect(p.l < q.r - 1 && q.l < p.r - 1 && p.t < q.b - 1 && q.t < p.b - 1).toBe(false);
    });
  }
});

test("a department is the same planet as on the map of all departments", () => {
  expect(planetOf("D001")).toBe(0); expect(planetOf("D019")).toBe(18); expect(planetOf("D021")).toBe(20 % LOOKS.length); expect(planetOf(undefined, 3)).toBe(2);
});
