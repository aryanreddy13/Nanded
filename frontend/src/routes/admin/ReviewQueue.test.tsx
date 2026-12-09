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
  render(<ReviewQueue />);
  expect(await screen.findByText("Potholes near bus stand")).toBeInTheDocument();
  expect(screen.getByText("Big pothole at Loha bus stand")).toBeInTheDocument();
  expect(screen.getByText(/semantic/)).toBeInTheDocument();
  expect(screen.getByText("0.82")).toBeInTheDocument();
  expect(screen.getAllByText(/recommendation/i).length).toBeGreaterThan(0);
});
