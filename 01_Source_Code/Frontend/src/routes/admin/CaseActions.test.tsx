import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { CaseActions } from "./CaseActions";

const OWNER: client.OfficerSession = { token: "tok", officer_id: "D001", name: "Public Works Department", department_id: "D001", level: 1 };
const g: client.GrievanceDetail = {
  grievance_id: "NS-000001", status: "IN_PROGRESS", category_id: "C001", department_id: "D001", officer_id: "D001",
  taluka: "Loha", description: "pothole", summary_en: null, priority: "HIGH",
  priority_score: { value: 0.5, label: "recommendation" }, sensitive: false,
  submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [],
};

beforeEach(() => {
  act(() => client.session.set(OWNER));
  vi.spyOn(client.api, "closureReports").mockResolvedValue({ waiting: false, reports: [] });
});
afterEach(() => { act(() => client.session.clear()); vi.restoreAllMocks(); });

test("the department reports a closure with photos", async () => {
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
  expect(report).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ officer_id: "D001", action_text: "Filled the pothole", files: [photo] }));
  expect(await screen.findByRole("status")).toHaveTextContent(/citizen/i);
});

test("the department says which photo is from before the work", async () => {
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
  expect(await screen.findByRole("status")).toHaveTextContent(/supervisor.*no evidence/i);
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

test("the supervisor cannot report the closure", () => {
  act(() => client.session.set({ ...OWNER, officer_id: "SUPERVISOR", level: 2 }));
  render(<CaseActions g={g} onChanged={() => {}} />);
  expect(screen.queryByLabelText("What was done")).not.toBeInTheDocument();
});

test("a closed case offers no actions", () => {
  const { container } = render(<CaseActions g={{ ...g, status: "CLOSED" }} onChanged={() => {}} />);
  expect(container).toBeEmptyDOMElement();
});

test("a department that has not accepted the case cannot report on it", () => {
  const { container } = render(<CaseActions g={{ ...g, status: "ASSIGNED", handover: { waiting: true, assigned_at: null, accepted_at: null, supervisor_decides: false } }} onChanged={() => {}} />);
  expect(container).toBeEmptyDOMElement();
});

test("the supervisor sends the department an instruction", async () => {
  act(() => client.session.set({ ...OWNER, officer_id: "SUPERVISOR", level: 2 }));
  const order = vi.spyOn(client.api, "workOrder").mockResolvedValue({ work_order_id: 7, grievance_id: "NS-000001", status: "IN_PROGRESS" }), onChanged = vi.fn();
  render(<CaseActions g={g} onChanged={onChanged} />);
  await userEvent.type(screen.getByLabelText("What it should do"), "Fill the pothole today");
  await userEvent.click(screen.getByRole("button", { name: "Send the instruction" }));
  expect(order).toHaveBeenCalledWith({ grievance_id: "NS-000001", instructions: "Fill the pothole today" });
  expect(await screen.findByRole("status")).toHaveTextContent("sent to the department"); expect(onChanged).toHaveBeenCalled();
});
