import { sampleDepartment, sampleLink, sampleMap } from "./sampleMap";
import type { TalukaDepartment, TalukaMapData } from "../api/types";

const f = { count: 0, of: 0, points: 0 };
const real: TalukaMapData = {
  departments: Array.from({ length: 20 }, (_, i): TalukaDepartment => ({ department_id: `D${String(i + 1).padStart(3, "0")}`, name: `Office ${i + 1}`, score: null, orbit: "outer", enough_data: false, incidents: 0, needed: 3, work: 0,
    factors: { involvement: f, shared: f, dependency: f, handoff: f }, active_cases: 0, pending_tasks: 0 })),
  links: [], left_out: 1, since: "2026-07-01T00:00:00Z", updated_at: null, weights: { involvement: .3, shared: .25, dependency: .25, handoff: .2 }, limits: { inner: 75, middle: 40 }, full_share: .5, min_incidents: 3, label: "recommendation",
  taluka: null, talukas: ["Loha"], days: 180, windows: [30, 180],
};

test("the sample keeps the real departments, uses every orbit and kind of link, and touches nothing", () => {
  const before = JSON.stringify(real), m = sampleMap(real);
  expect(m.departments.map((d) => [d.department_id, d.name])).toEqual(real.departments.map((d) => [d.department_id, d.name]));
  expect(new Set(m.departments.map((d) => d.orbit)).size).toBe(3);
  expect(new Set(m.links.map((l) => l.type)).size).toBe(6);
  expect(m.links.length).toBeGreaterThanOrEqual(12);
  expect(m.left_out).toBe(0);
  for (const d of m.departments) {  // the points follow the same limits as real ones
    if (d.score === null) { expect(d.orbit).toBe("outer"); continue; }
    expect(d.orbit).toBe(d.score >= 75 ? "inner" : d.score >= 40 ? "middle" : "outer");
    expect(Object.values(d.factors).reduce((s, x) => s + x.points, 0)).toBeCloseTo(d.score, 1);
  }
  expect(JSON.stringify(real)).toBe(before);
  expect(sampleMap(real)).toEqual(m);  // always the same
});

test("the panels of the sample agree with its map and never name a case", () => {
  const m = sampleMap(real), l = m.links[0], d = m.departments[0];
  const link = sampleLink(m, l.id), dep = sampleDepartment(m, d.department_id);
  expect(link.why).toMatch(/^Sample/); expect(link.departments.map((x) => x.department_id)).toEqual(l.departments); expect(link.count).toBe(l.count);
  expect(dep.links).toHaveLength(m.links.filter((x) => x.a === d.department_id || x.b === d.department_id).length);
  expect(dep.score).toBe(d.score); expect(dep.cases).toEqual([]); expect(link.cases).toEqual([]);
});

test("a small domain gets a smaller sample", () => {
  const m = sampleMap({ ...real, departments: real.departments.slice(0, 4) }), ids = m.departments.map((d) => d.department_id);
  expect(m.links.length).toBeGreaterThan(0);
  for (const l of m.links) expect(ids.includes(l.a) && ids.includes(l.b)).toBe(true);
});
