import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import { Alerts } from "./Alerts";
import * as client from "../../api/client";

const ALERT = { id: 7, kind: "escalation", grievance_id: "NS-000001", checkpoint: "escalate", tier: "Critical",
  message: "escalated NS-000001 to level 2", acknowledged_by: null, created_at: "2026-12-01T10:00:00Z" };

test("Alerts acknowledge calls API and displays mock cadence tiers", async () => {
  vi.spyOn(client.api, "alerts").mockResolvedValue([ALERT]);
  vi.spyOn(client.api, "alertsCadence").mockResolvedValue({
    working_hours: [9, 18],
    mock_only: true,
    policy: "RULE-9",
    tiers: [
      { tier: "Critical", channels: ["ivr"], every_minutes: 30, supervisor_sms: true, until_ack: true },
      { tier: "Low", channels: ["email"], digest: "daily" },
    ],
  });
  const ack = vi.spyOn(client.api, "ackAlert").mockResolvedValue({ ...ALERT, acknowledged_by: "sup-1" });
  render(<Alerts />);
  expect(await screen.findByText(/escalated NS-000001/)).toBeInTheDocument();
  expect(screen.getAllByText("Critical")[0]).toHaveClass("bg-red-600");
  expect(screen.getByText(/All mock channels/i)).toBeInTheDocument();
  expect(screen.getByText(/IVR \+ Supervisor SMS · every 30 min/i)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: /acknowledge/i }));
  await waitFor(() => expect(ack).toHaveBeenCalledWith(7));
});
