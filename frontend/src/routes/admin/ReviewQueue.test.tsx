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

test("Reassign suggestion approves with the chosen officer", async () => {
  const { fireEvent, waitFor } = await import("@testing-library/react");
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 9, kind: "reassign", grievance_id: "NS-000005", reason: "D001-O5 at 80% load (recommendation)", created_at: "",
      grievance: { status: "ASSIGNED", category_id: "C001", priority: "MEDIUM", sensitive: false },
      payload: { current_officer: "D001-O5", eligible_officers: ["D001-O1", "D001-O2"], label: "recommendation" } },
  ]);
  const decide = vi.spyOn(client.api, "decide").mockResolvedValue({ state: "approved" });
  vi.spyOn(client.userId, "get").mockReturnValue("sup-1");
  render(<ReviewQueue />);
  const select = await screen.findByLabelText(/reassign to/i);
  fireEvent.change(select, { target: { value: "D001-O2" } });
  fireEvent.click(screen.getByRole("button", { name: /reassign/i }));
  await waitFor(() => expect(decide).toHaveBeenCalledWith(9, { decision: "approve", officer_id: "D001-O2", approved_by: "sup-1" }));
});

test("ReviewQueue disables actions without login and enforces supervisor role", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 12, kind: "supervisor", grievance_id: "NS-000010", reason: "outside configured jurisdiction", created_at: "",
      grievance: { status: "HUMAN_REVIEW", category_id: "C001", priority: "MEDIUM", sensitive: false }, payload: {} },
  ]);
  const { rerender } = render(<ReviewQueue currentUser="" currentLevel={0} />);
  expect(await screen.findByText(/Choose an officer to act/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();

  rerender(<ReviewQueue currentUser="D001-O2" currentLevel={1} />);
  expect(screen.getByText(/requires supervisor/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();

  rerender(<ReviewQueue currentUser="D001-O1" currentLevel={2} />);
  expect(screen.getByRole("button", { name: "Approve" })).toBeEnabled();
});

test("ReviewQueue demo AI suggests close on sensitive case shows RULE-1 refusal", async () => {
  const { fireEvent, waitFor } = await import("@testing-library/react");
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    { id: 15, kind: "sensitive", grievance_id: "NS-000051", reason: "Shield Mode: C017", created_at: "",
      grievance: { status: "HUMAN_REVIEW", category_id: "C017", priority: "CRITICAL", sensitive: true }, payload: {} },
  ]);
  vi.spyOn(client.api, "aiSuggest").mockRejectedValue(
    new client.ApiError(403, { rule_id: "RULE-1", reason: "sensitive category: never auto-closed, human review only" }),
  );
  render(<ReviewQueue currentUser="D017-O1" currentLevel={2} demoMode />);
  const btn = await screen.findByRole("button", { name: /AI suggests close/i });
  fireEvent.click(btn);
  await waitFor(() => {
    expect(screen.getByRole("alert")).toHaveTextContent("RULE-1");
  });
});

test("ReviewQueue closure verification displays geo_mismatch, fast closure, reused check without officer reliability", async () => {
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([
    {
      id: 18,
      kind: "closure",
      grievance_id: "NS-000053",
      reason: "RULE-CLOSE-EVIDENCE: closure evidence failed",
      created_at: "",
      grievance: { status: "IN_PROGRESS", category_id: "C001", priority: "HIGH", sensitive: false },
      payload: {
        checks: {
          geo_ok: false, geo_km: 16.02, speed_ratio: 0.0014,
          red_flags: ["geo_mismatch"], flags: ["fast_closure"], reused: [], location_source: "exif",
        },
        fcaw: {
          function: "closure_risk", score: 0.78, tier: "High", withheld_signals: 1, label: "recommendation",
          contributions: { evidence_match: 0.30, geo_time_consistency: 0.15, closure_speed_vs_norm: 0.15 },
        },
      },
    },
  ]);
  const { container } = render(<ReviewQueue currentUser="D001-O1" currentLevel={2} />);
  expect(await screen.findByText(/geo_mismatch: 16.02 km away/i)).toBeInTheDocument();
  expect(screen.getByText(/fast closure/i)).toBeInTheDocument();
  expect(screen.getByText(/reused-evidence check: clear \(0 matches\)/i)).toBeInTheDocument();
  expect(screen.getByText(/Stays open \(IN_PROGRESS\)/i)).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/officer_reliability|officer reliability/i);
});
