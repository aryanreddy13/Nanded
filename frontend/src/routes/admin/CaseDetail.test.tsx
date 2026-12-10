import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import * as client from "../../api/client";
import { CaseDetail } from "./CaseDetail";

test("CaseDetail renders ETA range, P(miss), 50/75/pre-breach checkpoints, and timeline reminders/escalations", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue({
    grievance_id: "NS-000037",
    status: "ASSIGNED",
    category_id: "C001",
    department_id: "D001",
    officer_id: "D001-O3",
    taluka: "Hadgaon",
    description: "Deep pothole near Hadgaon hospital road.",
    summary_en: "Deep pothole near Hadgaon hospital road.",
    priority: "HIGH",
    priority_score: { value: 0.76, label: "recommendation" },
    sensitive: false,
    submitted_at: "2026-12-06T10:00:00Z",
    due_at: "2026-12-11T10:00:00Z",
    delay: { p_miss: 0.27, eta_low: "2026-12-07", eta_high: "2026-12-11", label: "recommendation" },
    checkpoints: [
      { kind: "remind", percent: 50, label: "50% Remind", due_at: "2026-12-08T22:00:00Z", fired_at: "2026-12-08T22:05:00Z" },
      { kind: "workload", percent: 75, label: "75% Workload check", due_at: "2026-12-10T04:00:00Z", fired_at: null },
      { kind: "escalate", percent: 90, label: "Pre-breach (90%)", due_at: "2026-12-10T22:00:00Z", fired_at: null },
    ],
    reminders_sent: 1,
    notifications: [
      { id: 1, channel: "ivr", recipient_ref: "officer:D001-O3", template: "reminder_high", tier: "High", body: "50% SLA reminder", at: "2026-12-08T22:05:00Z" },
    ],
    alerts: [
      { id: 2, kind: "escalation", checkpoint: "escalate", tier: "High", message: "escalated NS-000037 to District Collector", acknowledged_by: null, at: "2026-12-10T22:05:00Z" },
    ],
    history: [
      { from: null, to: "SUBMITTED", actor: "HUMAN", at: "2026-12-06T10:00:00Z", note: "submitted" },
    ],
  });
  vi.spyOn(client.api, "fcaw").mockResolvedValue({
    grievance_id: "NS-000037", computed_signals: 5, recomputed_signals: 0,
    priority: null, delay_risk: null, routing_confidence: null, closure_risk: null, root_cause: null,
  });
  vi.spyOn(client.api, "why").mockResolvedValue({
    grievance_id: "NS-000037", language: "en", department: "Public Works Department",
    routed_because: "PWD matched", top_precedents: [], eta_range: ["2026-12-07", "2026-12-11"], label: "recommendation",
  });
  vi.spyOn(client.api, "auditLogs").mockResolvedValue([]);

  render(<CaseDetail id="NS-000037" onClose={() => {}} demoMode />);
  expect(await screen.findByText(/ETA range:/i)).toBeInTheDocument();
  expect(screen.getAllByText(/2026-12-07 to 2026-12-11/).length).toBeGreaterThanOrEqual(1);
  expect(screen.getByText(/27%/)).toBeInTheDocument();
  expect(screen.getByText("50% Remind")).toBeInTheDocument();
  expect(screen.getByText("75% Workload check")).toBeInTheDocument();
  expect(screen.getByText("Pre-breach (90%)")).toBeInTheDocument();
  expect(screen.getByText(/\[mock ivr\] → officer:D001-O3/i)).toBeInTheDocument();
  expect(screen.getByText(/escalated NS-000037 to District Collector/i)).toBeInTheDocument();
});
