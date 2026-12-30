import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import * as client from "../../api/client";
import { AreaIncidents } from "./AreaIncidents";
import { CaseSame } from "./CaseSame";
import { Queue } from "./Queue";

vi.mock("leaflet", () => {
  const layer = { addTo: () => layer, setRadius: vi.fn(), getBounds: vi.fn(), remove: vi.fn() };
  const map = { setView: () => map, fitBounds: vi.fn(), remove: vi.fn() };
  return { default: { map: () => map, tileLayer: () => layer, circle: () => layer } };
});
afterEach(() => vi.restoreAllMocks());

const update = (more: Partial<client.CitizenUpdate>): client.CitizenUpdate => ({
  id: 7, kind: "urgent", reason: "worse", text: "Water is in the house", language: "en", at: "2026-12-30T08:00:00Z", from_follower: false, urgent: true, emergency: false,
  reply_by: "2026-12-30T12:00:00Z", late: false, answer: null, answered_at: null, answered_by: null, photos: [], ...more });
const g = (more: Partial<client.GrievanceDetail>): client.GrievanceDetail => ({
  grievance_id: "NS-000001", status: "ASSIGNED", category_id: "C008", department_id: "D003", officer_id: "D003", taluka: "Loha", description: "", summary_en: null, priority: "HIGH", priority_score: null,
  sensitive: false, submitted_at: "2026-12-30T07:00:00Z", due_at: "2027-01-01T07:00:00Z", history: [], people: 2, citizen_updates: [], followers: [], linked_cases: [], ...more });

test("the department sees that the citizen says urgent, and answers", async () => {
  const answer = vi.spyOn(client.api, "answerUpdate").mockResolvedValue({ id: 7 }), changed = vi.fn();
  render(<CaseSame g={g({ citizen_updates: [update({})] })} supervisor={false} onChanged={changed} />);
  expect(screen.getByText("Citizen says urgent: it got worse", { exact: false })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Answer to the citizen"), "A team is on the way");
  await userEvent.click(screen.getByRole("button", { name: "Send answer" }));
  expect(answer).toHaveBeenCalledWith("NS-000001", 7, "A team is on the way");
  expect(changed).toHaveBeenCalled();
  expect(screen.queryByRole("button", { name: "Mark as an area incident" })).toBeNull();
});

test("the supervisor marks an area incident with a title and a size", async () => {
  vi.spyOn(client.api, "areaOf").mockResolvedValue({ centre: { lat: 18.9, lon: 77.1 }, radius_m: 500, max_radius_m: 30000 });
  const start = vi.spyOn(client.api, "startArea").mockResolvedValue({ id: 1 }), changed = vi.fn();
  render(<CaseSame g={g({})} supervisor onChanged={changed} />);
  await userEvent.click(screen.getByRole("button", { name: "Mark as an area incident" }));
  expect(await screen.findByRole("img", { name: /within 500 m/ })).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Title people will read"), "Flood in Loha");
  await userEvent.click(screen.getByRole("button", { name: "Start the area incident" }));
  expect(start).toHaveBeenCalledWith({ grievance_id: "NS-000001", title: "Flood in Loha", radius_m: 500 });
  expect(changed).toHaveBeenCalled();
});

test("a confidential case shows no count and cannot become an area incident", () => {
  render(<CaseSame g={g({ people: null, sensitive: true })} supervisor onChanged={() => {}} />);
  expect(screen.queryByRole("button")).toBeNull();
});

test("only the supervisor ends an area incident", async () => {
  vi.spyOn(client.api, "areaIncidents").mockResolvedValue([{ id: 3, title: "Flood in Loha", radius_m: 8000, started_at: "", centre: null, grievance_id: "NS-000001", people: 50, people_text: "", problem: "Flooding",
    place: "Loha", department: "Water", status: "ASSIGNED", status_text: "", due_at: "", area_title: "Flood in Loha" }]);
  const end = vi.spyOn(client.api, "endArea").mockResolvedValue({ id: 3 });
  const { unmount } = render(<AreaIncidents supervisor={false} />);
  expect(await screen.findByText("50 people reported this")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "End" })).toBeNull();
  unmount();
  render(<AreaIncidents supervisor />);
  await userEvent.click(await screen.findByRole("button", { name: "End" }));
  expect(end).toHaveBeenCalledWith(3);
});

test("the queue shows the count, marks urgent and personal help, and sorts by people", async () => {
  const row = { grievance_id: "NS-000001", category_id: "C008", department_id: "D003", officer_id: null, taluka: "Loha", priority: "HIGH", priority_score: 0.5, status: "ASSIGNED", summary_en: "Flood", sentiment: null,
    sensitive: false, policy_reason: null, confidence: { value: null, label: "" }, submitted_at: "2026-12-30T07:00:00Z", due_at: "2027-01-01T07:00:00Z" };
  const queue = vi.spyOn(client.api, "queue").mockResolvedValue([{ ...row, people: 47, urgent: true }, { ...row, grievance_id: "NS-000002", people: 1, link_kind: "help", main_case_id: "NS-000001" }]);
  render(<Queue onOpen={() => {}} />);
  expect(await screen.findByText("47 people reported this")).toBeInTheDocument();
  expect(screen.getByText("1 person reported this")).toBeInTheDocument();
  expect(screen.getByText("Citizen says urgent, answer needed")).toBeInTheDocument();
  expect(screen.getByText("Needs help personally, near NS-000001")).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Sort cases"), "people");
  expect(queue).toHaveBeenLastCalledWith("people");
});
