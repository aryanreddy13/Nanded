import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import { Track } from "./Track";

test("Track shows 'Is it fixed?' to confirm provisional close and Dispute on pending review -> REOPENED", async () => {
  const prov = {
    grievance_id: "NS-000052", status: "PROVISIONALLY_CLOSED", category_id: "C001", department_id: "D001",
    officer_id: "D001-O2", taluka: "Nanded", description: "Broken manhole cover", summary_en: "Broken manhole cover",
    priority: "HIGH", priority_score: { value: 0.68, label: "recommendation" }, sensitive: false,
    submitted_at: "2026-12-06T10:00:00Z", due_at: "2026-12-11T10:00:00Z", pending_closure_review: false,
    history: [{ from: "IN_PROGRESS", to: "PROVISIONALLY_CLOSED", actor: "AI_SYSTEM", at: "2026-12-10T10:00:00Z", note: "closure verified" }],
  };
  const closed = { ...prov, status: "CLOSED" };
  const sus = {
    grievance_id: "NS-000053", status: "IN_PROGRESS", category_id: "C001", department_id: "D001",
    officer_id: "D001-O5", taluka: "Loha", description: "Road shoulder washed away", summary_en: "Road shoulder washed away",
    priority: "HIGH", priority_score: { value: 0.74, label: "recommendation" }, sensitive: false,
    submitted_at: "2026-12-10T10:00:00Z", due_at: "2026-12-15T10:00:00Z", pending_closure_review: true,
    history: [{ from: "SUBMITTED", to: "IN_PROGRESS", actor: "AI_SYSTEM", at: "2026-12-10T10:02:00Z", note: "assigned" }],
  };
  const reopened = {
    ...sus, status: "REOPENED", priority: "CRITICAL", pending_closure_review: false,
    history: [...sus.history, { from: "IN_PROGRESS", to: "REOPENED", actor: "CITIZEN", at: "2026-12-10T10:15:00Z", note: "citizen dispute: still damaged" }],
  };

  vi.spyOn(client.api, "grievance")
    .mockResolvedValueOnce(prov)
    .mockResolvedValueOnce(closed)
    .mockResolvedValueOnce(sus)
    .mockResolvedValueOnce(reopened);
  vi.spyOn(client.api, "why").mockRejectedValue(new Error("skip"));
  const confirmSpy = vi.spyOn(client.api, "confirmResolution").mockResolvedValue({ grievance_id: "NS-000052", status: "CLOSED" });
  const disputeSpy = vi.spyOn(client.api, "disputeResolution").mockResolvedValue({ grievance_id: "NS-000053", status: "REOPENED" });

  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000052");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  expect(await screen.findByText(/Is it fixed\?/i)).toBeInTheDocument();
  await userEvent.type(screen.getByPlaceholderText(/Phone/i), "9000000052");
  await userEvent.click(screen.getByRole("button", { name: "Confirm resolved" }));
  await waitFor(() => expect(confirmSpy).toHaveBeenCalledWith("NS-000052", { phone: "9000000052" }));
  expect(await screen.findByText(/Confirmed: CLOSED/i)).toBeInTheDocument();

  await userEvent.clear(screen.getByPlaceholderText("NS-000001"));
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000053");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  expect(await screen.findByText(/Officer D001-O5/i)).toBeInTheDocument();
  await userEvent.clear(screen.getByPlaceholderText(/Phone/i));
  await userEvent.type(screen.getByPlaceholderText(/Phone/i), "9000000053");
  await userEvent.type(screen.getByPlaceholderText(/Dispute reason/i), "still damaged");
  await userEvent.click(screen.getByRole("button", { name: "Dispute / Reopen" }));
  await waitFor(() => expect(disputeSpy).toHaveBeenCalledWith("NS-000053", { phone: "9000000053", reason: "still damaged" }));
  expect(await screen.findByText(/Priority CRITICAL/i)).toBeInTheDocument();
});
