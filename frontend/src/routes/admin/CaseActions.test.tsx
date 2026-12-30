import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { CaseActions } from "./CaseActions";

const OWNER: client.OfficerSession = { token: "tok", officer_id: "D001-O2", name: "A", department_id: "D001", level: 1 };
const g: client.GrievanceDetail = {
  grievance_id: "NS-000001", status: "IN_PROGRESS", category_id: "C001", department_id: "D001", officer_id: "D001-O2",
  taluka: "Loha", description: "pothole", summary_en: null, priority: "HIGH",
  priority_score: { value: 0.5, label: "recommendation" }, sensitive: false,
  submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [], acknowledged: [{ officer_id: "D001-O2", at: "2026-12-01T11:00:00Z" }],
};

beforeEach(() => {
  act(() => client.session.set(OWNER));
  vi.spyOn(client.api, "closureReports").mockResolvedValue({ waiting: false, reports: [] });
  vi.spyOn(client.api, "orderOfficers").mockResolvedValue([
    { officer_id: "D001-O2", name: "A", level: 1, open: 1, max_load: 10, covers: true },
    { officer_id: "D001-O3", name: "B", level: 1, open: 0, max_load: 10, covers: false },
  ]);
});
afterEach(() => { act(() => client.session.clear()); vi.restoreAllMocks(); });

test("an officer gives the work to a sub officer and stays responsible", async () => {
  const order = vi.spyOn(client.api, "workOrder").mockResolvedValue({ work_order_id: 7, grievance_id: "NS-000001", status: "IN_PROGRESS" });
  const onChanged = vi.fn();
  render(<CaseActions g={g} onChanged={onChanged} />);
  await screen.findByRole("option", { name: /D001-O3/ });
  expect(screen.getByLabelText("Who does the work")).toHaveValue("D001-O2");
  expect(screen.getByRole("option", { name: "Myself" })).toBeInTheDocument();
  expect(screen.getByText(/You stay responsible for the case/)).toBeInTheDocument();
  await userEvent.selectOptions(screen.getByLabelText("Who does the work"), "D001-O3");
  await userEvent.type(screen.getByLabelText("Instructions"), "Fill the pothole");
  await userEvent.click(screen.getByRole("button", { name: "Give the work" }));
  expect(order).toHaveBeenCalledWith({ grievance_id: "NS-000001", officer_id: "D001-O3", instructions: "Fill the pothole" });
  expect(await screen.findByRole("status")).toHaveTextContent("Work order 7");
  expect(onChanged).toHaveBeenCalled();
});

test("the officer acknowledges first; work and report come after that", async () => {
  const ack = vi.spyOn(client.api, "acknowledge").mockResolvedValue({ grievance_id: "NS-000001" }), onChanged = vi.fn();
  const { rerender } = render(<CaseActions g={{ ...g, status: "ASSIGNED", acknowledged: [] }} onChanged={onChanged} />);
  expect(screen.queryByLabelText("What was done")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Acknowledge" }));
  expect(ack).toHaveBeenCalledWith("NS-000001"); expect(onChanged).toHaveBeenCalled();
  rerender(<CaseActions g={{ ...g, status: "ASSIGNED" }} onChanged={onChanged} />);
  expect(screen.getByLabelText("What was done")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Acknowledge" })).toBeNull();
});

test("a case only a supervisor can pass on says so", async () => {
  vi.spyOn(client.api, "orderOfficers").mockResolvedValue([{ officer_id: "D001-O2", name: "A", level: 1, open: 1, max_load: 10, covers: true }]);
  render(<CaseActions g={g} onChanged={() => {}} />);
  expect(await screen.findByText("Only a supervisor can give this case to somebody else.")).toBeInTheDocument();
  expect(screen.queryByText(/sub officer/)).toBeNull();
});

test("an officer who may not give this work gets no form for it", async () => {
  vi.spyOn(client.api, "orderOfficers").mockResolvedValue([]);
  act(() => client.session.set({ ...OWNER, officer_id: "D001-O3" }));
  render(<CaseActions g={g} onChanged={() => {}} />);
  expect(await screen.findByText(/Only D001-O2/)).toBeInTheDocument();
  expect(screen.queryByLabelText("Instructions")).toBeNull();
});

test("the assigned officer reports a closure with photos", async () => {
  const report = vi.spyOn(client.api, "closureReport").mockResolvedValue({
    grievance_id: "NS-000001", status: "PROVISIONALLY_CLOSED", outcome: "provisionally_closed", red_flags: [], reused: [], rule_id: "OK",
  });
  render(<CaseActions g={g} onChanged={() => {}} />);
  const photo = new File(["x"], "after.png", { type: "image/png" });
  await userEvent.type(screen.getByLabelText("What was done"), "Done");
  expect(screen.getByText(/at least 5 characters/)).toBeInTheDocument();  // says why the button is grey
  await userEvent.clear(screen.getByLabelText("What was done"));
  await userEvent.type(screen.getByLabelText("What was done"), "Filled the pothole");
  expect(screen.queryByText(/at least 5 characters/)).toBeNull();
  await userEvent.upload(screen.getByLabelText("Photos"), photo);
  await userEvent.click(screen.getByRole("button", { name: "Submit the final report" }));
  expect(report).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ officer_id: "D001-O2", action_text: "Filled the pothole", files: [photo] }));
  expect(await screen.findByRole("status")).toHaveTextContent(/citizen/i);
});

test("the officer says which photo is from before the work", async () => {
  const report = vi.spyOn(client.api, "closureReport").mockResolvedValue({
    grievance_id: "NS-000001", status: "PROVISIONALLY_CLOSED", outcome: "provisionally_closed", red_flags: [], reused: [], rule_id: "OK",
  });
  render(<CaseActions g={g} onChanged={() => {}} />);
  await userEvent.type(screen.getByLabelText("What was done"), "Filled the pothole");
  await userEvent.upload(screen.getByLabelText("Photos"), [new File(["x"], "one.png", { type: "image/png" }), new File(["y"], "two.png", { type: "image/png" })]);
  await userEvent.selectOptions(screen.getByLabelText("one.png"), "before");
  await userEvent.click(screen.getByRole("button", { name: "Submit the final report" }));
  expect(report).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ stages: ["before", "after"] }));
});

test("a closure held for review says why", async () => {
  vi.spyOn(client.api, "closureReport").mockResolvedValue({
    grievance_id: "NS-000001", status: "IN_PROGRESS", outcome: "human_verification", red_flags: ["no_evidence"], reused: [], rule_id: "RULE-1",
  });
  render(<CaseActions g={g} onChanged={() => {}} />);
  await userEvent.type(screen.getByLabelText("What was done"), "Filled the pothole");
  await userEvent.click(screen.getByRole("button", { name: "Submit the final report" }));
  expect(await screen.findByRole("status")).toHaveTextContent(/senior officer.*no evidence/i);
});

test("a photo that still shows the problem is named as a recommendation", async () => {
  vi.spyOn(client.api, "closureReport").mockResolvedValue({
    grievance_id: "NS-000001", status: "IN_PROGRESS", outcome: "human_verification", red_flags: ["photo_shows_problem"], reused: [],
    rule_id: "RULE-CLOSE-EVIDENCE",
    photo_check: { checked: 1, failed: 0, still_shows: "Pothole on road", confidence: 0.88, label: "recommendation" },
  });
  render(<CaseActions g={g} onChanged={() => {}} />);
  await userEvent.type(screen.getByLabelText("What was done"), "Filled the pothole");
  await userEvent.click(screen.getByRole("button", { name: "Submit the final report" }));
  expect(await screen.findByRole("status")).toHaveTextContent(/Pothole on road.*88%.*recommendation/);
});

test("other officers cannot report the closure", () => {
  act(() => client.session.set({ ...OWNER, officer_id: "D001-O1", level: 2 }));
  render(<CaseActions g={g} onChanged={() => {}} />);
  expect(screen.queryByLabelText("What was done")).not.toBeInTheDocument();
  expect(screen.getByText(/only D001-O2/i)).toBeInTheDocument();
});

test("a closed case offers no actions", () => {
  const { container } = render(<CaseActions g={{ ...g, status: "CLOSED" }} onChanged={() => {}} />);
  expect(container).toBeEmptyDOMElement();
});

test("a supervisor assigns a case that has no officer and no category", async () => {
  act(() => client.session.set({ ...OWNER, officer_id: "D001-O1", level: 2 }));
  vi.spyOn(client.api, "categories").mockResolvedValue([{ category_id: "C001", category: "Roads", subcategory: "Potholes" }]);
  vi.spyOn(client.api, "assignees").mockResolvedValue({ covered: false, officers: [{ officer_id: "D001-O3", name: "B", level: 1, open: 0, max_load: 10 }] });
  const assign = vi.spyOn(client.api, "assign").mockResolvedValue({ officer_id: "D001-O3", status: "ASSIGNED" });
  const onChanged = vi.fn();
  render(<CaseActions g={{ ...g, status: "HUMAN_REVIEW", officer_id: null, category_id: null }} onChanged={onChanged} />);
  expect(screen.getByRole("button", { name: "Assign" })).toBeDisabled();
  await screen.findByRole("option", { name: "Roads / Potholes" });
  await userEvent.selectOptions(screen.getByLabelText("Category"), "C001");
  expect(await screen.findByText(/No officer covers this taluka/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Assign" }));
  expect(assign).toHaveBeenCalledWith("NS-000001", { officer_id: "D001-O3", category_id: "C001" });
  expect(await screen.findByRole("status")).toHaveTextContent("Assigned to D001-O3");
  expect(onChanged).toHaveBeenCalled();
});

test("a field officer is not offered to assign", () => {
  render(<CaseActions g={{ ...g, status: "HUMAN_REVIEW", officer_id: null }} onChanged={() => {}} />);
  expect(screen.queryByRole("button", { name: "Assign" })).not.toBeInTheDocument();
});
