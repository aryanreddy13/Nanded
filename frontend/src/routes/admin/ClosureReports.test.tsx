import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { CaseActions } from "./CaseActions";
import { ReviewQueue } from "./ReviewQueue";

const reports: client.ClosureReports = { waiting: true, reports: [
  { id: 2, officer_id: "D004-O3", action_text: "Patient treated", at: "2026-12-30T01:00:00Z", files: [{ id: 7, taken_at: null, has_location: true }] },
  { id: 1, officer_id: "D004-O3", action_text: "Older note", at: "2026-12-29T01:00:00Z", files: [] },
] };
beforeEach(() => {
  URL.createObjectURL = vi.fn(() => "blob:after"); URL.revokeObjectURL = vi.fn();
  vi.spyOn(client.api, "closureReports").mockResolvedValue(reports);
  vi.spyOn(client.api, "workload").mockResolvedValue([]);
});
afterEach(() => { act(() => client.session.clear()); vi.restoreAllMocks(); });

test("a supervisor sees the officer's note and photo before deciding", async () => {
  const file = vi.spyOn(client.api, "evidence").mockResolvedValue(new Blob(["x"]));
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([{ id: 13, kind: "closure", grievance_id: "NS-000006", reason: "RULE-1", created_at: "",
    grievance: { status: "IN_PROGRESS", category_id: "C030", priority: "HIGH", sensitive: true, officer_id: "D004-O3" }, payload: {} }]);
  render(<ReviewQueue currentUser="D004-O1" currentLevel={2} />);
  expect(await screen.findByText("Patient treated")).toBeInTheDocument();
  expect(await screen.findByRole("img", { name: "Photo from the officer" })).toHaveAttribute("src", "blob:after");
  expect(file).toHaveBeenCalledWith("NS-000006", 7);
  expect(screen.getByText(/No time given, location given/)).toBeInTheDocument();
  expect(screen.queryByText("Older note")).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Not fixed" })).toBeEnabled();
});

test("an officer cannot send a second report while one waits", async () => {
  act(() => client.session.set({ token: "t", officer_id: "D004-O3", name: "A", department_id: "D004", level: 1 }));
  render(<CaseActions onChanged={() => {}} g={{ grievance_id: "NS-000006", status: "IN_PROGRESS", category_id: "C030", department_id: "D004", officer_id: "D004-O3",
    taluka: "Loha", description: "x", summary_en: null, priority: "HIGH", priority_score: null, sensitive: true, submitted_at: "", due_at: "", history: [], acknowledged: [{ officer_id: "D004-O3", at: "" }] }} />);
  expect(await screen.findByText(/waiting for a senior officer/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Submit the final report" })).not.toBeInTheDocument();
});
