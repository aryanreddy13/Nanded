import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, vi } from "vitest";
import * as client from "../../api/client";
import { VerificationPanel } from "./VerificationPanel";

afterEach(() => vi.restoreAllMocks());

const cycle = (more: Partial<client.VerificationCycleItem> = {}): client.VerificationCycleItem => ({
  id: 4, number: 1, state: "CITIZEN_UNRESPONSIVE", result: "FLAGGED", opened_at: "2026-12-10T10:00:00Z", asked_at: null, reminders_sent: 2, last_reminder_at: null,
  unresponsive_at: null, escalated_at: null, ended_at: null, policy_version: 1,
  report: { id: 1, officer_id: "D001-O2", action_text: "Filled the pothole", created_at: "2026-12-10T10:00:00Z" },
  evidence: [{ id: 9, stage: "before", media_type: "image/jpeg", sha256: null, uploaded_at: "2026-12-10T10:00:00Z", url: "/api/verification/photo/e/9?until=1&sig=x" }],
  report_check: { result: "FLAGGED", next_action: "x", findings: [{ code: "reused_evidence", result: "FLAGGED" }] }, citizen_answer: null, field_verifications: [], events: [], ...more,
});
const view = (can: client.VerificationAct[], more: Partial<client.VerificationCycleItem> = {}): client.VerificationView => ({
  grievance_id: "NS-000001", status: "PROVISIONALLY_CLOSED", latest_state: null, cycles: [cycle(more)], label: "recommendation", can,
  inspectors: [{ officer_id: "D002-O3", name: "Inspector Three", department_id: "D002" }],
});

test("shows the photos, and offers only what the server allows", async () => {
  vi.spyOn(client.api, "verification").mockResolvedValue(view(["reject"]));
  render(<VerificationPanel id="NS-000001" version={0} />);
  expect(await screen.findByRole("img", { name: "Before the work" })).toHaveAttribute("src", `${client.BASE}/api/verification/photo/e/9?until=1&sig=x`);
  expect(screen.getByText(/Reused evidence/)).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Accept and close" })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Send somebody/ })).not.toBeInTheDocument();
});

test("a repair is sent back only with a reason", async () => {
  vi.spyOn(client.api, "verification").mockResolvedValue(view(["reject"]));
  const decide = vi.spyOn(client.api, "decideVerification").mockResolvedValue({ grievance_id: "NS-000001", status: "REOPENED", cycle_state: "SUPERVISOR_REJECTED" });
  const changed = vi.fn();
  render(<VerificationPanel id="NS-000001" version={0} onChanged={changed} />);
  await userEvent.click(await screen.findByRole("button", { name: "Not fixed, reopen" }));
  const form = screen.getByRole("form", { name: "Not fixed, reopen" });
  expect(within(form).getByRole("button", { name: "Not fixed, reopen" })).toBeDisabled();
  await userEvent.type(within(form).getByLabelText(/reason/i), "The hole is still there");
  await userEvent.click(within(form).getByRole("button", { name: "Not fixed, reopen" }));
  expect(decide).toHaveBeenCalledWith("NS-000001", { decision: "reject", note: "The hole is still there" });
  expect(changed).toHaveBeenCalled();
});

test("a supervisor sends somebody who may inspect", async () => {
  vi.spyOn(client.api, "verification").mockResolvedValue(view(["inspect"]));
  const send = vi.spyOn(client.api, "assignFieldVerification").mockResolvedValue({ task_id: "NS-000001-T1", cycle_id: 4, grievance_id: "NS-000001" });
  render(<VerificationPanel id="NS-000001" version={0} />);
  await userEvent.click(await screen.findByRole("button", { name: "Send somebody to look" }));
  await userEvent.selectOptions(screen.getByLabelText("Who looks at it"), "D002-O3");
  await userEvent.click(within(screen.getByRole("form", { name: "Send somebody to look" })).getByRole("button", { name: "Send somebody to look" }));
  expect(send).toHaveBeenCalledWith("NS-000001", { officer_id: "D002-O3", note: "" });
});

test("the inspector says what was found, with photos", async () => {
  vi.spyOn(client.api, "verification").mockResolvedValue(view(["outcome"], { field_verifications: [{ task_id: "NS-000001-T1", assigned_at: "2026-12-11T10:00:00Z", outcome: null, note: "Look", recorded_at: null }] }));
  const save = vi.spyOn(client.api, "recordFieldOutcome").mockResolvedValue({ task_id: "NS-000001-T1", outcome: "NOT_RESOLVED" });
  render(<VerificationPanel id="NS-000001" version={0} />);
  await userEvent.click(await screen.findByRole("button", { name: "Record the inspection" }));
  const form = screen.getByRole("form", { name: "Record the inspection" });
  await userEvent.selectOptions(within(form).getByLabelText("What you found"), "NOT_RESOLVED");
  await userEvent.type(within(form).getByLabelText(/describe/i), "Water still stands there");
  const file = new File(["x"], "a.jpg", { type: "image/jpeg" });
  await userEvent.upload(within(form).getByLabelText(/Photos/), file);
  await userEvent.click(within(form).getByRole("button", { name: "Record the inspection" }));
  expect(save).toHaveBeenCalledWith("NS-000001", "NS-000001-T1", { outcome: "NOT_RESOLVED", note: "Water still stands there", files: [file] });
});
