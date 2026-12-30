import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import * as client from "../../api/client";
import { VerificationQueue } from "./VerificationQueue";

test("VerificationQueue renders supervisor buckets and officer stats", async () => {
  vi.spyOn(client.api, "verificationQueue").mockResolvedValue({
    disputed: [
      { cycle_id: 1, grievance_id: "NS-000001", number: 1, state: "CITIZEN_REJECTED", result: "FLAGGED", officer_id: "D001-O1", priority: "HIGH", sensitive: false, opened_at: "2026-12-10T10:00:00Z", reminders_sent: 1, can: [], can_decide: false },
    ],
    flagged: [],
    insufficient: [],
    pending_field: [],
    unresponsive: [],
    verification_required: [], more_evidence: [], awaiting_citizen: [],
    officer_stats: [{ officer_id: "D001-O1", submitted: 3, confirmed: 1, rejected: 1, flagged: 1 }],
    label: "recommendation",
  });

  render(<VerificationQueue onOpen={() => {}} version={0} onChanged={() => {}} />);
  expect(await screen.findByText("NS-000001")).toBeInTheDocument();
  expect(screen.getByText(/Citizen rejected/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /accept|reopen|evidence/i })).not.toBeInTheDocument(); // it is being repaired again
  expect(screen.getByText("D001-O1")).toBeInTheDocument();
  expect(screen.getByText(/Silence never closes a case/i)).toBeInTheDocument();
});
