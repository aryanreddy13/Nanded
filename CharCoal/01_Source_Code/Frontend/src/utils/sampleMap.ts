import type { TalukaDepartment, TalukaDepartmentDetail, TalukaLink, TalukaLinkDetail, TalukaMapData } from "../api/types";

/** Made-up figures and links on the real list of departments, to show what the map looks like once records exist. It lives
 *  only on the screen: nothing is written or counted anywhere, and no case is named. */
type Type = TalukaLink["type"];
// [from, to, kind, how often]: the numbers are places in the list of departments
const LINKS: [number, number, Type, number][] = [
  [0, 1, "dependency", 9], [1, 2, "joint", 7], [0, 4, "dependency", 4], [2, 3, "shared", 11], [5, 7, "handoff", 4], [0, 10, "resource", 5], [6, 8, "joint", 3],
  [3, 9, "history", 2], [11, 14, "joint", 2], [12, 0, "handoff", 3], [15, 16, "joint", 4], [18, 4, "dependency", 2],
];
const POINTS = [86.5, 79, 63.5, 58, 52.5, 47, 44.5, 41, 33, 28.5, 49.5, 24, 21.5, 18, 15.5, 31, 26, null, 12, null];
const CASES = [14, 11, 8, 9, 6, 4, 3, 5, 2, 1, 4, 2, 1, 2, 0, 3, 2, 0, 1, 0];
const WHY: Record<Type, string> = {
  dependency: "one department waits for the other's work before it can start its own.", joint: "both departments have a part in the same cases.", shared: "separate complaints in the same places point to a common problem.",
  handoff: "work is passed between them again and again.", resource: "they look after connected infrastructure.", history: "past cases happened in the same place, one after the other.",
};

export function sampleMap(real: TalukaMapData): TalukaMapData {
  const ids = real.departments.map((d) => d.department_id), { weights, limits } = real;
  const links = LINKS.filter(([a, b]) => a < ids.length && b < ids.length).map(([a, b, type, count]): TalukaLink => {
    const directed = type === "dependency" || type === "handoff" || type === "history";
    return { id: `${type}~${ids[a]}~${ids[b]}`, type, style: type === "dependency" ? "solid" : type === "history" ? "dotted" : "dashed", a: ids[a], b: ids[b], departments: [ids[a], ids[b]], count, weight: count,
      strength: Math.min(100, count * 8 + 10), open: Math.floor(count / 3), confirmed: count, from: directed ? ids[a] : null, to: directed ? ids[b] : null, both_ways: type === "handoff", last_at: null };
  });
  const departments = real.departments.map((d, i): TalukaDepartment => {
    const score = POINTS[i % POINTS.length], active_cases = CASES[i % CASES.length], work = 20;
    const part = (k: keyof typeof weights) => { const points = Math.round((score ?? 0) * weights[k] * 10) / 10; return { count: Math.round((score ?? 0) * 0.2), of: work, points }; };
    const factors = { involvement: part("involvement"), shared: part("shared"), dependency: part("dependency"), handoff: part("handoff") };
    const total = Math.round(Object.values(factors).reduce((s, x) => s + x.points, 0) * 10) / 10;
    return { ...d, score: score === null ? null : total, orbit: score === null || total < limits.middle ? "outer" : total < limits.inner ? "middle" : "inner", enough_data: score !== null, incidents: score === null ? 1 : work, work,
      active_cases, factors, pending_tasks: links.filter((l) => l.a === d.department_id || l.b === d.department_id).reduce((s, l) => s + l.open, 0) };
  });
  return { ...real, departments, links, left_out: 0, updated_at: null };
}

const nameOf = (m: TalukaMapData, id: string) => m.departments.find((d) => d.department_id === id)?.name ?? id;

export function sampleLink(m: TalukaMapData, id: string): TalukaLinkDetail {
  const l = m.links.find((x) => x.id === id)!;
  return { ...l, why: `Sample: ${WHY[l.type]}`, departments: l.departments.map((d) => ({ department_id: d, name: nameOf(m, d), part: "sample" })), categories: [], reports: l.count, incidents: l.count, solved: l.count - l.open,
    cases: [], tasks: [], unresolved: [], handoffs: [], assets: [], past: [], enough_data: true, label: m.label };
}

export function sampleDepartment(m: TalukaMapData, id: string): TalukaDepartmentDetail {
  const d = m.departments.find((x) => x.department_id === id)!, mine = m.links.filter((l) => l.a === id || l.b === id), waits = mine.filter((l) => l.type === "dependency");
  const other = (l: TalukaLink) => (l.a === id ? l.b : l.a), count = (l: TalukaLink) => ({ department_id: other(l), name: nameOf(m, other(l)), count: l.count });
  return { ...d, pending_tasks: [], links: mine.map((l) => ({ ...l, other: other(l), other_name: nameOf(m, other(l)) })), depends_on: waits.filter((l) => l.from === id).map(count), depended_on_by: waits.filter((l) => l.to === id).map(count),
    cases: [], hotspots: [], recent: [], label: m.label };
}
