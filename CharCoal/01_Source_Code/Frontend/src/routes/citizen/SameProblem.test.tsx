import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import * as client from "../../api/client";
import { NearbyIncidents } from "../home/NearbyIncidents";
import { Chat } from "./Chat";
import { Track } from "./Track";

const draft = (more: Partial<client.Draft> = {}): client.Draft => ({
  draft_id: "d1", language: "en", description: "Water in our lane", missing_details: [], follow_up: null, ready_to_confirm: true, shield: false, reply_text: "Ready", category_guess: null,
  category_suggestion: { category_id: "C008", label: "Blocked drainage", confidence: 0.9 }, location: { taluka: "Loha", locality: null }, summary_en: "", sentiment: "calm", review_hint: null, ...more,
} as client.Draft);
const match = (more: Partial<client.SameMatch> = {}): client.SameMatch => ({
  kind: "area", sure: true, grievance_id: "NS-000001", people: 12, people_text: "12 people reported this", problem: "Blocked drainage", place: "Loha", department: "Water", status: "ASSIGNED",
  status_text: "With the department", due_at: "2027-01-04T10:00:00Z", area_title: null, choices: ["same", "help", "different"], text: "Water is working on it, due 4 January.", ...more,
});

beforeEach(() => { sessionStorage.clear(); localStorage.clear(); client.citizen.set({ token: "t", expires_at: Date.now() / 1000 + 999, phone: "9876500001" }); });
afterEach(() => { vi.restoreAllMocks(); client.citizen.clear(); });

async function send(d = draft()) {
  vi.spyOn(client.api, "draft").mockResolvedValue(d);
  render(<Chat />);
  await userEvent.type(screen.getByRole("textbox", { name: "Describe your problem…" }), "Water in our lane{Enter}");
  await userEvent.click(await screen.findByRole("button", { name: "Confirm and submit" }));
}

test("joining is one tap and shows the shared number with the count", async () => {
  vi.spyOn(client.api, "same").mockResolvedValue({ match: match(), emergency_banner: null });
  const submit = vi.spyOn(client.api, "submit");
  const join = vi.spyOn(client.api, "join").mockResolvedValue({ ...match(), people: 13, joined: true, first: false });
  await send();
  expect(await screen.findByText("12 people reported this")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Same problem, join" }));
  expect(await screen.findByText("NS-000001")).toBeInTheDocument();
  expect(screen.getByText("13 people reported this")).toBeInTheDocument();
  expect(join).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ draft_id: "d1", phone: "9876500001" }));
  expect(submit).not.toHaveBeenCalled();
});

test("whoever needs help themself gets their own case and the numbers to call", async () => {
  vi.spyOn(client.api, "same").mockResolvedValue({ match: match(), emergency_banner: null });
  vi.spyOn(client.api, "helpMe").mockResolvedValue({ grievance_id: "NS-000009", main_case_id: "NS-000001", status: "SUBMITTED", new: true, banner: "Call 112" });
  await send();
  await userEvent.click(await screen.findByRole("button", { name: "I need help myself" }));
  expect(await screen.findByText("NS-000009")).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "112" })).toHaveAttribute("href", "tel:112");
  expect(screen.getByRole("link", { name: "108" })).toBeInTheDocument();
});

test("a different problem is sent as a new complaint", async () => {
  vi.spyOn(client.api, "same").mockResolvedValue({ match: match(), emergency_banner: null });
  const submit = vi.spyOn(client.api, "submit").mockResolvedValue({ grievance_id: "NS-000010", status: "SUBMITTED", people: 1 });
  await send();
  await userEvent.click(await screen.findByRole("button", { name: "This is a different problem" }));
  expect(await screen.findByText("1 person reported this")).toBeInTheDocument();
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ different: true, draft_id: "d1" }));
});

test("the citizen's own case: urgent asks why", async () => {
  vi.spyOn(client.api, "same").mockResolvedValue({ match: match({ kind: "mine", people: 1, choices: ["details", "urgent", "different"] }), emergency_banner: null });
  const add = vi.spyOn(client.api, "addUpdate").mockResolvedValue({ id: 1, grievance_id: "NS-000001", urgent: true, why: null, emergency: false, reply_by: null, status: "ASSIGNED", banner: null });
  await send();
  expect(await screen.findByRole("heading", { name: "You already reported this" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "It has become urgent" }));
  expect(add).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "It got worse" }));
  expect(await screen.findByText(/has to answer you/)).toBeInTheDocument();
  expect(add).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ kind: "urgent", reason: "worse", text: "Water in our lane" }));
});

test("an unsure match is asked as a question", async () => {
  vi.spyOn(client.api, "same").mockResolvedValue({ match: match({ sure: false }), emergency_banner: null });
  await send();
  expect(await screen.findByRole("heading", { name: "Is it this one?" })).toBeInTheDocument();
});

test.each([["looking fails", draft(), 1], ["it is an emergency", draft({ emergency: true }), 0]])("the complaint is sent at once when %s", async (_, d, looked) => {
  const same = vi.spyOn(client.api, "same").mockRejectedValue(new Error("off"));
  vi.spyOn(client.api, "submit").mockResolvedValue({ grievance_id: "NS-000011", status: "SUBMITTED", people: 1 });
  await send(d);
  expect(await screen.findByText("NS-000011")).toBeInTheDocument();
  expect(same).toHaveBeenCalledTimes(looked);
});

const detail = (more: Partial<client.GrievanceDetail>): client.GrievanceDetail => ({
  grievance_id: "NS-000001", status: "PROVISIONALLY_CLOSED", category_id: "C008", department_id: "D003", officer_id: "D003", taluka: "Loha", description: "", summary_en: null, priority: null,
  priority_score: null, sensitive: false, submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [], people: 3, ...more,
});
async function track(g: client.GrievanceDetail) {
  vi.spyOn(client.api, "grievance").mockResolvedValue(g);
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000001");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  expect(await screen.findByText("3 people reported this")).toBeInTheDocument();
}

test("a follower cannot approve, but can say that the problem is still there", async () => {
  const still = vi.spyOn(client.api, "still").mockResolvedValue({ grievance_id: "NS-000012", main_case_id: "NS-000001", status: "SUBMITTED", new: true, banner: null });
  await track(detail({ my_role: "follower" }));
  expect(screen.getByText("Work reported, waiting for the first citizen to confirm")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Send me the code" })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Still a problem at my place" }));
  expect(await screen.findByText(/NS-000012/)).toBeInTheDocument();
  expect(still).toHaveBeenCalledTimes(1);
});

test("a refusal by the server shows the same to a follower the page did not know", async () => {
  vi.spyOn(client.api, "confirmCode").mockRejectedValue(new client.ApiError(403, { code: "first_citizen_only", message: "no" }));
  await track(detail({ my_role: null }));
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  expect(await screen.findByRole("button", { name: "Still a problem at my place" })).toBeInTheDocument();
});

test("the first citizen adds details to an open case", async () => {
  const add = vi.spyOn(client.api, "addUpdate").mockResolvedValue({ id: 1, grievance_id: "NS-000001", urgent: false, why: null, emergency: false, reply_by: null, status: "ASSIGNED", banner: null });
  await track(detail({ my_role: "first", status: "ASSIGNED" }));
  await userEvent.type(screen.getByLabelText("What should the department know?"), "It is deeper now");
  await userEvent.click(screen.getByRole("button", { name: "Add to the case" }));
  expect(await screen.findByText(/were added to this case/)).toBeInTheDocument();
  expect(add).toHaveBeenCalledWith("NS-000001", { kind: "details", text: "It is deeper now", language: "en" });
});

test("the home page shows an area incident with one tap to join, or a login first", async () => {
  vi.spyOn(client.api, "areaNear").mockResolvedValue([{ ...match(), area_title: "Flood in Loha", area_id: 4 }]);
  vi.spyOn(client.api, "join").mockResolvedValue({ ...match(), people: 13, joined: true, first: false });
  const { unmount } = render(<MemoryRouter><NearbyIncidents /></MemoryRouter>);
  const box = await screen.findByRole("region", { name: "Reported near you" });
  expect(within(box).getByRole("heading", { name: "Flood in Loha" })).toBeInTheDocument();
  await userEvent.click(within(box).getByRole("button", { name: "Same problem, join" }));
  expect(await screen.findByText("13 people reported this")).toBeInTheDocument();
  unmount();
  client.citizen.clear();
  render(<MemoryRouter><NearbyIncidents /></MemoryRouter>);
  expect(await screen.findByRole("link", { name: "Log in to join" })).toHaveAttribute("href", "/login?next=/");
});
