import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { Queue } from "./Queue";
import * as client from "../../api/client";

test("Queue shows recommendation badge on scores", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([
    { grievance_id: "NS-000001", category_id: "C001", department_id: "D001", officer_id: null, taluka: "Loha",
      priority: "HIGH", priority_score: 0.52, status: "HUMAN_REVIEW", summary_en: "Potholes", sentiment: "frustrated",
      sensitive: false, policy_reason: "RULE-12 confidence below 0.7", confidence: { value: 0.62, label: "recommendation" },
      submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-06T10:00:00Z" },
  ]);
  render(<Queue onOpen={() => {}} />);
  expect(await screen.findByText("NS-000001")).toBeInTheDocument();
  expect(screen.getAllByText(/recommendation/i).length).toBeGreaterThan(0);
  expect(screen.getByText(/RULE-12/)).toBeInTheDocument();
  expect(screen.getByText("0.62")).toBeInTheDocument();
});
