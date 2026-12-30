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
  render(<ReviewQueue currentUser="SUPERVISOR" currentLevel={2} />);
  expect(await screen.findByText("Potholes near bus stand")).toBeInTheDocument();
  expect(screen.getByText("Big pothole at Loha bus stand")).toBeInTheDocument();
  expect(screen.getByText(/semantic/)).toBeInTheDocument();
  expect(screen.getByText("0.82")).toBeInTheDocument();
  expect(screen.getAllByText(/recommendation/i).length).toBeGreaterThan(0);
});

test("ReviewQueue disables actions without login and enforces supervisor role", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 12, kind: "closure", grievance_id: "NS-000010", reason: "geo_mismatch", created_at: "",
      grievance: { status: "HUMAN_REVIEW", category_id: "C001", priority: "MEDIUM", sensitive: false, department_id: "D001" }, payload: {} },
  ]);
  const { rerender } = render(<ReviewQueue currentUser="" currentLevel={0} />);
  expect(await screen.findByText(/Log in to act/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();

  rerender(<ReviewQueue currentUser="D001" currentLevel={1} />);
  expect(screen.getByText(/requires supervisor/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();

  rerender(<ReviewQueue currentUser="SUPERVISOR" currentLevel={2} />);
  expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
});

test("closure verification is reserved for supervisors", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 13, kind: "closure", grievance_id: "NS-000011", reason: "geo_mismatch", created_at: "",
      grievance: { status: "IN_PROGRESS", category_id: "C001", priority: "MEDIUM", sensitive: false }, payload: {} },
  ]);
  render(<ReviewQueue currentUser="D001" currentLevel={1} />);
  expect(await screen.findByRole("button", { name: "Approve" })).toBeDisabled();
});

test("a case that waits for information stays listed and can still be decided", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 8, kind: "closure", grievance_id: "NS-000002", reason: "no evidence", created_at: "", state: "info_requested", asked_by: "SUPERVISOR",
      grievance: { status: "HUMAN_REVIEW", category_id: "C011", priority: "HIGH", sensitive: false, department_id: "D004" }, payload: {} },
  ]);
  render(<ReviewQueue currentUser="SUPERVISOR" currentLevel={2} />);
  expect(await screen.findByText(/Waiting for more information, asked by SUPERVISOR/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Request info" })).not.toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
});

test("the choice of a department is not listed here: it has its own section", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 5, kind: "unidentified", grievance_id: "NS-000004", reason: "no department", created_at: "", grievance: { status: "HUMAN_REVIEW", category_id: null, priority: "HIGH", sensitive: false }, payload: {} },
  ]);
  render(<ReviewQueue currentUser="SUPERVISOR" currentLevel={2} />);
  expect(await screen.findByText("Nothing is waiting for review.")).toBeInTheDocument();
});
