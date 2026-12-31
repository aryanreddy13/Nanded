import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { CaseHandover } from "./CaseHandover";

const guess: client.Guess = { department_id: "D001", department_name: "Public Works Department", category_id: "C001", work: "Roads / Potholes", score: 81.4, reasons: ["the kind of problem"], profile: "roads", weights_version: 1 };
const handover: client.Handover = { waiting: true, assigned_at: "2026-12-01T10:00:00Z", accepted_at: null, supervisor_decides: false, can: ["accept", "transfer"], final: false, ai_unsure: true, ranking: [guess], transfers: 0, max_transfers: 3, accept_by: "2026-12-02T10:00:00Z", moves: [] };
const g: client.GrievanceDetail = {
  grievance_id: "NS-000001", status: "ASSIGNED", category_id: "C001", department_id: "D001", officer_id: "D001", taluka: "Loha", description: "pothole", summary_en: null, priority: "HIGH",
  priority_score: null, sensitive: false, submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [], handover,
};
const places: client.Place[] = [
  { department_id: "D001", name: "Public Works Department", has_it: true, any_work: false, works: [{ category_id: "C001", name: "Roads / Potholes", confidential: false }] },
  { department_id: "D002", name: "Water Supply Department", has_it: false, any_work: false, works: [{ category_id: "C003", name: "Water / Leak", confidential: false }, { category_id: "C004", name: "Water / No supply", confidential: false }] },
  { department_id: "D009", name: "Revenue Department", has_it: false, any_work: true, works: [] },
];
beforeEach(() => { vi.spyOn(client.api, "places").mockResolvedValue(places); });
afterEach(() => vi.restoreAllMocks());

test("a department accepts its case with one press", async () => {
  const accept = vi.spyOn(client.api, "accept").mockResolvedValue({ status: "IN_PROGRESS" }), onChanged = vi.fn();
  render(<CaseHandover g={g} onChanged={onChanged} />);
  expect(screen.getByText(/AI was not sure/)).toBeInTheDocument();
  expect(screen.getAllByText(/recommendation/).length).toBeGreaterThan(0);
  expect(screen.getByText("81")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Accept" }));
  expect(accept).toHaveBeenCalledWith("NS-000001");
  expect(await screen.findByRole("status")).toHaveTextContent("Accepted"); expect(onChanged).toHaveBeenCalled();
});

test("a transfer needs the department, the type of problem and a reason", async () => {
  const transfer = vi.spyOn(client.api, "transfer").mockResolvedValue({ state: "asked", why: "this department had the case before" });
  render(<CaseHandover g={g} onChanged={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "Transfer to another department" }));
  await screen.findByRole("option", { name: "Water Supply Department" });
  expect(screen.queryByRole("option", { name: /Public Works/ })).not.toBeInTheDocument();
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Department" }), "D002");
  await userEvent.type(screen.getByLabelText("Why does it belong there?"), "A pipe is leaking");
  expect(screen.getByRole("button", { name: "Transfer" })).toBeDisabled();
  await userEvent.selectOptions(screen.getByLabelText("Type of problem"), "C003");
  await userEvent.click(screen.getByRole("button", { name: "Transfer" }));
  expect(transfer).toHaveBeenCalledWith("NS-000001", { department_id: "D002", category_id: "C003", reason: "A pipe is leaking" });
  expect(await screen.findByRole("status")).toHaveTextContent("The supervisor decides now: this department had the case before");
});

test("a department without types of its own keeps the type of the complaint", async () => {
  const transfer = vi.spyOn(client.api, "transfer").mockResolvedValue({ state: "done", why: null });
  render(<CaseHandover g={g} onChanged={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "Transfer to another department" }));
  await screen.findByRole("option", { name: "Revenue Department" });
  await userEvent.selectOptions(screen.getByRole("combobox", { name: "Department" }), "D009");
  expect(screen.queryByLabelText("Type of problem")).not.toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Why does it belong there?"), "Land record");
  await userEvent.click(screen.getByRole("button", { name: "Transfer" }));
  expect(transfer).toHaveBeenCalledWith("NS-000001", { department_id: "D009", category_id: undefined, reason: "Land record" });
});

test("after the supervisor's choice the department can only accept", () => {
  render(<CaseHandover g={{ ...g, handover: { ...handover, can: ["accept"], final: true } }} onChanged={() => {}} />);
  expect(screen.getByRole("button", { name: "Accept" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Transfer/ })).not.toBeInTheDocument();
});

test("the supervisor shares the work with a supporting department", async () => {
  const assign = vi.spyOn(client.api, "assign").mockResolvedValue({ department_id: "D001", status: "ASSIGNED" });
  render(<CaseHandover g={{ ...g, officer_id: null, status: "HUMAN_REVIEW", handover: { ...handover, waiting: false, can: ["place"] } }} onChanged={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "Choose the department" }));
  await screen.findByRole("option", { name: /Public Works/ });
  expect(screen.getByRole("combobox", { name: "Department" })).toHaveValue("D001");
  await userEvent.click(screen.getByText("More departments, or a new type of problem"));
  await userEvent.click(screen.getByRole("button", { name: "Add a supporting department" }));
  await userEvent.selectOptions(screen.getByLabelText("Work of a supporting department"), "D002|C003");
  await userEvent.type(screen.getByLabelText("What it has to do"), "Close the leak");
  await userEvent.click(screen.getByLabelText("Only after the main department is done"));
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(assign).toHaveBeenCalledWith("NS-000001", { department_id: "D001", category_id: "C001", secondary: [{ department_id: "D002", category_id: "C003", description: "Close the leak", after_primary: true }] });
});

test("a refusal of the server is shown, and nothing is reported as done", async () => {
  vi.spyOn(client.api, "accept").mockRejectedValue(new client.ApiError(409, "the case was transferred already"));
  render(<CaseHandover g={g} onChanged={() => {}} />);
  await userEvent.click(screen.getByRole("button", { name: "Accept" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("The case was transferred already");
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
});
