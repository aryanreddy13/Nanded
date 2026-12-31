import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import type { OfficerOverview, TalukaDepartment, TalukaLink, TalukaLinkDetail, TalukaMapData } from "../../api/client";
import { Overview } from "./Overview";
import { TalukaMap } from "./TalukaMap";

const f = { count: 0, of: 0, points: 0 };
const dep = (i: number, more: Partial<TalukaDepartment> = {}): TalukaDepartment => ({ department_id: `D${i}`, name: `Office ${i} Department`, score: null, orbit: "outer", enough_data: false, incidents: 0, needed: 3, work: 0,
  factors: { involvement: f, shared: f, dependency: f, handoff: f }, active_cases: 0, pending_tasks: 0, ...more });
const link = (type: TalukaLink["type"], a: string, b: string, more: Partial<TalukaLink> = {}): TalukaLink => ({ id: `${type}~${a}~${b}`, type, style: "dashed", a, b, departments: [a, b], count: 2, weight: 2, strength: null, open: 1, confirmed: 0,
  from: null, to: null, both_ways: false, last_at: null, ...more });
const map: TalukaMapData = {
  departments: [dep(1, { score: 80, orbit: "inner", enough_data: true }), dep(2, { score: 50, orbit: "middle", enough_data: true }), ...Array.from({ length: 18 }, (_, i) => dep(i + 3))],
  links: [link("dependency", "D1", "D2", { from: "D1", to: "D2" }), link("joint", "D1", "D2", { departments: ["D1", "D2", "D5"] }), link("history", "D3", "D4")], left_out: 1, since: "2026-07-01T00:00:00Z", updated_at: "2026-12-29T10:00:00Z",
  weights: { involvement: .3, shared: .25, dependency: .25, handoff: .2 }, limits: { inner: 75, middle: 40 }, full_share: .5, min_incidents: 3, label: "recommendation", taluka: null, talukas: ["Loha", "Nanded"], days: 180, windows: [30, 180],
};
const detail = {
  ...map.links[1], why: "They have tasks in the same case.", departments: [1, 2, 5].map((i) => ({ department_id: `D${i}`, name: `Office ${i} Department`, part: "1 task" })), categories: [], reports: 1, incidents: 1, solved: 0,
  cases: [{ grievance_id: "NS-000007", category: "Water / Leak", status: "ASSIGNED", priority: "HIGH", taluka: "Loha", locality: "Main road", submitted_at: "2026-12-20T10:00:00Z", departments: ["D1", "D2", "D5"] }],
  tasks: [], unresolved: [], handoffs: [], assets: [], past: [], enough_data: false, label: "recommendation",
} as TalukaLinkDetail;
const overview = (head: string[]): OfficerOverview => ({
  officer: { officer_id: "D001-O1", name: "Head", department_id: "D1", department_name: "Office", level: 2, role: "Supervisor", jurisdiction_talukas: ["Loha"], head_of_talukas: head },
  counts: { assigned_grievances: 0, new_attention: 0, pending_tasks: 0, in_progress_tasks: 0, blocked_tasks: 0, overdue_tasks: 0, awaiting_citizen_response: 0, awaiting_verification: 0, pending_inspections: 0 },
  priority_queue: [], recent_activity: [],
});

afterEach(() => vi.restoreAllMocks());

test("every department and its full name are there, and every link can be opened", async () => {
  vi.spyOn(client.api, "talukaMap").mockResolvedValue(map);
  const one = vi.spyOn(client.api, "talukaLink").mockResolvedValue(detail);
  const onOpen = vi.fn();
  render(<TalukaMap onOpen={onOpen} version={0} />);
  expect(await screen.findAllByTestId(/^planet-/)).toHaveLength(20);
  expect(screen.getAllByTestId(/^link-/)).toHaveLength(3);
  expect(screen.getByRole("button", { name: /Office 3 Department: too few records/ })).toBeInTheDocument();
  expect(screen.getByText(/1 confidential case is left out/)).toBeInTheDocument();
  await userEvent.click(screen.getByTestId("link-joint~D1~D2"));
  const panel = await screen.findByRole("dialog", { name: "Work on the same case" });
  expect(await within(panel).findByText("3 departments involved")).toBeInTheDocument();
  expect(within(panel).getAllByText("1 task")).toHaveLength(3);
  expect(one).toHaveBeenCalledWith("joint~D1~D2", { taluka: undefined, days: undefined });
  await userEvent.click(within(panel).getByRole("button", { name: "NS-000007" }));
  expect(onOpen).toHaveBeenCalledWith("NS-000007");
  expect(screen.getAllByTestId(/^planet-/)).toHaveLength(20);  // the map is still there
  await userEvent.keyboard("{Escape}");
  expect(screen.queryByRole("dialog")).toBeNull();
});

test("the legend hides a kind of link, never a department, and the taluka is asked of the server", async () => {
  const load = vi.spyOn(client.api, "talukaMap").mockResolvedValue(map);
  render(<TalukaMap onOpen={vi.fn()} version={0} />);
  await userEvent.click(await screen.findByRole("button", { name: /Possible, from past cases/, pressed: true }));
  expect(screen.getAllByTestId(/^link-/)).toHaveLength(2);
  expect(screen.getAllByTestId(/^planet-/)).toHaveLength(20);
  await userEvent.selectOptions(screen.getByLabelText("Taluka"), "Loha");
  expect(load).toHaveBeenLastCalledWith({ taluka: "Loha", days: undefined });
});

test("only a Taluka Head gets the map, between the cards and the priority grievances", async () => {
  const load = vi.spyOn(client.api, "talukaMap").mockResolvedValue(map);
  const what = vi.spyOn(client.api, "officerOverview").mockResolvedValue(overview([]));
  const { unmount } = render(<Overview onOpen={vi.fn()} onNavigate={vi.fn()} version={0} />);
  await screen.findByText("Priority grievances");
  expect(load).not.toHaveBeenCalled();
  unmount();
  what.mockResolvedValue(overview(["Loha"]));
  render(<Overview onOpen={vi.fn()} onNavigate={vi.fn()} version={0} />);
  const heading = await screen.findByText(/How the departments work together/);
  const after = (a: Element, b: Element) => !!(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
  expect(after(screen.getByText("Pending inspections"), heading)).toBe(true);
  expect(after(heading, screen.getByText("Priority grievances"))).toBe(true);
  expect(after(screen.getByText("Priority grievances"), screen.getByText("Recent activity"))).toBe(true);
});

test("a planet says its points and cases in words, and everything works without 3D", async () => {
  vi.spyOn(client.api, "talukaMap").mockResolvedValue({ ...map, departments: [dep(1, { score: 80, orbit: "inner", enough_data: true, active_cases: 4 }), dep(2)] });
  render(<TalukaMap onOpen={vi.fn()} version={0} />);  // jsdom has no WebGL: the plain planets stay
  expect(await screen.findByTestId("planet-D1")).toHaveTextContent("80 points, 4 active");
  expect(screen.getByTestId("planet-D2")).toHaveTextContent(/^Office 2$/);
  expect(screen.getAllByTestId("plain-planet")).toHaveLength(2);
  expect(screen.getByText(/Size: active grievances/)).toBeInTheDocument();
});

test("without connecting records a sample is shown, always named as such, and asks the server for nothing", async () => {
  vi.spyOn(client.api, "talukaMap").mockResolvedValue({ ...map, links: [] });
  const one = vi.spyOn(client.api, "talukaLink");
  render(<TalukaMap onOpen={vi.fn()} version={0} />);
  expect(await screen.findByText(/these figures and links are made up/)).toBeInTheDocument();
  expect(screen.getAllByTestId(/^link-/).length).toBeGreaterThan(10);
  await userEvent.click(screen.getAllByTestId(/^link-/)[0]);
  expect(within(await screen.findByRole("dialog")).getByText("Sample data, not your records.")).toBeInTheDocument();
  expect(one).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Your records" }));
  expect(screen.queryAllByTestId(/^link-/)).toHaveLength(0);
  expect(screen.queryByText(/made up/)).toBeNull();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getAllByTestId(/^planet-/)).toHaveLength(20);
});
