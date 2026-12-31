import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import { Alerts } from "./Alerts";
import * as client from "../../api/client";

const ALERT = { id: 7, kind: "escalation", grievance_id: "NS-000001", checkpoint: "escalate", tier: "Critical",
  message: "escalated NS-000001 to level 2", acknowledged_by: null, created_at: "2026-12-01T10:00:00Z" };

test("Alerts acknowledge calls API", async () => {
  vi.spyOn(client.api, "alerts").mockResolvedValue([ALERT]);
  const ack = vi.spyOn(client.api, "ackAlert").mockResolvedValue({ ...ALERT, acknowledged_by: "sup-1" });
  render(<Alerts />);
  expect(await screen.findByText(/escalated NS-000001/)).toBeInTheDocument();
  expect(screen.getByText("Critical")).toHaveClass("bg-red-600");
  fireEvent.click(screen.getByRole("button", { name: /acknowledge/i }));
  await waitFor(() => expect(ack).toHaveBeenCalledWith(7));
});
