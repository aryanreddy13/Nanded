import { SIZE, SUN, solar, waves, type SolarTask } from "./solar";

const task = (number: number, after: number[] = [], more: Partial<SolarTask> = {}): SolarTask => ({ number, status: "READY", primary: number === 1, after, ...more });
const burst = [task(1, [], { status: "COMPLETED" }), task(2), task(3, [1], { status: "BLOCKED" })];

test("each task comes after everything it waits for", () => {
  expect([...waves([task(1), task(2), task(3, [1, 2]), task(4, [3])]).entries()]).toEqual([[1, 0], [2, 0], [3, 1], [4, 2]]);
});

test("a circle in the data cannot hang the picture", () => {
  expect(solar([task(1, [2]), task(2, [1])]).planets).toHaveLength(2);
});

test("the main department is nearest to the sun, and an arrow is met once its task is done", () => {
  const { planets, links } = solar(burst);
  const far = (p: { x: number; y: number }) => Math.hypot(p.x - SIZE / 2, p.y - SIZE / 2);
  const [main, ...others] = planets;
  expect(main.task.number).toBe(1);
  others.forEach((p) => expect(far(p)).toBeGreaterThan(far(main)));
  expect(links.map((l) => [l.from, l.to, l.met])).toEqual([[1, 3, true]]);
});

test.each([1, 2, 3, 5, 8, 11])("%i planets stay inside the picture and apart from each other and the sun", (count) => {
  for (const chain of [false, true]) {
    const { planets } = solar(Array.from({ length: count }, (_, i) => task(i + 1, chain && i ? [i] : [])));
    planets.forEach((p, i) => {
      expect(Math.min(p.x, p.y, SIZE - p.x, SIZE - p.y)).toBeGreaterThanOrEqual(p.r + 9);
      expect(Math.hypot(p.x - SIZE / 2, p.y - SIZE / 2)).toBeGreaterThan(p.r + SUN);
      planets.slice(i + 1).forEach((q) => expect(Math.hypot(p.x - q.x, p.y - q.y)).toBeGreaterThan(p.r + q.r));
    });
  }
});
