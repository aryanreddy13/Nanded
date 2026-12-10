import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { Incidents } from "./Incidents";
import * as client from "../../api/client";

test("Incidents lists linked grievances with distinct citizens and opens case on click", async () => {
  vi.spyOn(client.api, "incidents").mockResolvedValue([
    { incident_id: "INC-00001", grievance_ids: ["NS-000001", "NS-000002"], distinct_citizens: 2, departments: ["D001"],
      statuses: { "NS-000001": "ASSIGNED", "NS-000002": "ASSIGNED" }, created_at: "2026-12-01T10:00:00Z", created_by: "r1" },
  ]);
  const onOpen = vi.fn();
  render(<Incidents onOpen={onOpen} />);
  expect(await screen.findByText("INC-00001")).toBeInTheDocument();
  expect(screen.getByText(/2 distinct citizens/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /NS-000001/ }));
  expect(onOpen).toHaveBeenCalledWith("NS-000001");
});
