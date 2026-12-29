import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { ReviewQueue } from "./ReviewQueue";
import * as client from "../../api/client";

test("ReviewQueue shows duplicate pairs side by side with FCAW contributions", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 3, kind: "dup", grievance_id: "NS-000002", reason: "possible duplicate of NS-000001", created_at: "2026-12-01",
      grievance: { status: "ASSIGNED", category_id: "C001", priority: "HIGH", sensitive: false },
      payload: { candidate_id: "NS-000001", label: "recommendation",
        fcaw: { score: 0.82, contributions: { semantic: 0.4, geo: 0.3, time: 0.12 }, label: "recommendation" } } },
  ]);
  vi.spyOn(client.api, "grievance").mockImplementation(async (id: string) => ({
    grievance_id: id, status: "ASSIGNED", category_id: "C001", department_id: "D001", officer_id: null, taluka: "Loha",
    description: id === "NS-000001" ? "Potholes near bus stand" : "Big pothole at Loha bus stand",
    summary_en: null, priority: "HIGH", priority_score: { value: 0.5, label: "recommendation" }, sensitive: false,
    submitted_at: "", due_at: "", history: [] }));
  render(<ReviewQueue currentUser="D001-O1" currentLevel={2} />);
  expect(await screen.findByText("Potholes near bus stand")).toBeInTheDocument();
  expect(screen.getByText("Big pothole at Loha bus stand")).toBeInTheDocument();
  expect(screen.getByText(/semantic/)).toBeInTheDocument();
  expect(screen.getByText("0.82")).toBeInTheDocument();
  expect(screen.getAllByText(/recommendation/i).length).toBeGreaterThan(0);
});

test("Reassign suggestion approves with the chosen officer", async () => {
  const { fireEvent, waitFor } = await import("@testing-library/react");
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 9, kind: "reassign", grievance_id: "NS-000005", reason: "D001-O5 at 80% load (recommendation)", created_at: "",
      grievance: { status: "ASSIGNED", category_id: "C001", priority: "MEDIUM", sensitive: false },
      payload: { current_officer: "D001-O5", eligible_officers: ["D001-O1", "D001-O2"], label: "recommendation" } },
  ]);
  const decide = vi.spyOn(client.api, "decide").mockResolvedValue({ state: "approved" });
  render(<ReviewQueue currentUser="D001-O1" currentLevel={2} />);
  const select = await screen.findByLabelText(/reassign to/i);
  fireEvent.change(select, { target: { value: "D001-O2" } });
  fireEvent.click(screen.getByRole("button", { name: /reassign/i }));
  await waitFor(() => expect(decide).toHaveBeenCalledWith(9, { decision: "approve", officer_id: "D001-O2" }));
});

test("ReviewQueue disables actions without login and enforces supervisor role", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 12, kind: "supervisor", grievance_id: "NS-000010", reason: "outside configured jurisdiction", created_at: "",
      grievance: { status: "HUMAN_REVIEW", category_id: "C001", priority: "MEDIUM", sensitive: false, officer_id: "D001-O2" }, payload: {} },
  ]);
  const { rerender } = render(<ReviewQueue currentUser="" currentLevel={0} />);
  expect(await screen.findByText(/Log in to act/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();

  rerender(<ReviewQueue currentUser="D001-O2" currentLevel={1} />);
  expect(screen.getByText(/requires supervisor/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();

  rerender(<ReviewQueue currentUser="D001-O1" currentLevel={2} />);
  expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
});

test("closure verification is reserved for supervisors", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 13, kind: "closure", grievance_id: "NS-000011", reason: "geo_mismatch", created_at: "",
      grievance: { status: "IN_PROGRESS", category_id: "C001", priority: "MEDIUM", sensitive: false }, payload: {} },
  ]);
  render(<ReviewQueue currentUser="D001-O2" currentLevel={1} />);
  expect(await screen.findByRole("button", { name: "Approve" })).toBeDisabled();
});

test("approving a case without an officer asks who takes it", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 5, kind: "supervisor", grievance_id: "NS-000004", reason: "no eligible officer", created_at: "2026-12-01",
      grievance: { status: "HUMAN_REVIEW", category_id: "C001", priority: "HIGH", sensitive: false, officer_id: null }, payload: {} },
  ]);
  vi.spyOn(client.api, "assignees").mockResolvedValue({ covered: false, officers: [{ officer_id: "D001-O2", name: "A", level: 1, open: 0, max_load: 10 }] });
  const decide = vi.spyOn(client.api, "decide").mockResolvedValue({ state: "approved" });
  render(<ReviewQueue currentUser="D001-O1" currentLevel={2} />);
  await screen.findByRole("option", { name: /D001-O2/ });
  expect(screen.queryByRole("button", { name: "Approve" })).not.toBeInTheDocument();
  screen.getByRole("button", { name: "Approve and assign" }).click();
  expect(await screen.findByText(/assigned to D001-O2/)).toBeInTheDocument();
  expect(decide).toHaveBeenCalledWith(5, { decision: "approve", officer_id: "D001-O2" });
});

test("a case that waits for information stays listed and can still be decided", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 8, kind: "supervisor", grievance_id: "NS-000002", reason: "outside", created_at: "", state: "info_requested", asked_by: "D001-O1",
      grievance: { status: "HUMAN_REVIEW", category_id: "C011", priority: "HIGH", sensitive: false, officer_id: "D004-O2" }, payload: {} },
  ]);
  render(<ReviewQueue currentUser="D001-O1" currentLevel={2} />);
  expect(await screen.findByText(/Waiting for more information, asked by D001-O1/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Request info" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
});
