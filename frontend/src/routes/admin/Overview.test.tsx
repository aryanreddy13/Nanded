import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import { Overview } from "./Overview";

const data: client.OfficerOverview = {
  officer: {
    officer_id: "D002-O1", name: "Pooja Deshmukh (Demo)", department_id: "D002",
    department_name: "Water Supply Department", level: 2, role: "Supervisor",
    jurisdiction_talukas: ["Nanded", "Loha"],
  },
  counts: {
    assigned_grievances: 4, new_attention: 1, pending_tasks: 2, in_progress_tasks: 1,
    blocked_tasks: 0, overdue_tasks: 1, awaiting_citizen_response: 1,
    awaiting_verification: 1, pending_inspections: 1,
  },
  priority_queue: [
    {
      kind: "overdue_task", urgency: 1, grievance_id: "NS-000010", category_id: "C003",
      location: "Loha", priority: "HIGH", status: "READY", due_at: "2026-12-29T10:00:00Z",
      action: "Overdue task NS-000010-T1 needs completion", department_id: "D002",
    },
  ],
  recent_activity: [
    { grievance_id: "NS-000010", to_status: "REOPENED", actor: "CITIZEN", note: "Still leaking", at: "2026-12-30T05:00:00Z" },
  ],
};

test("Overview renders officer identity, KPI cards, priority queue and navigates on click", async () => {
  vi.spyOn(client.api, "officerOverview").mockResolvedValue(data);

  const onOpen = vi.fn();
  const onNav = vi.fn();
  render(<Overview onOpen={onOpen} onNavigate={onNav} version={0} />);

  expect(await screen.findByText("Pooja Deshmukh (Demo)")).toBeInTheDocument();
  expect(screen.getByText(/Water Supply Department/)).toBeInTheDocument();
  expect(screen.getByText(/Overdue task NS-000010-T1 needs completion/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /Pending inspections/i }));
  expect(onNav).toHaveBeenCalledWith("hotspots");
});

test("an ordinary officer sees only figures and recent activity", async () => {
  const map = vi.spyOn(client.api, "talukaMap");
  vi.spyOn(client.api, "officerOverview").mockResolvedValue({ ...data, officer: { ...data.officer, level: 1, role: "Field Officer" } });
  render(<Overview onOpen={vi.fn()} onNavigate={vi.fn()} version={0} />);
  expect(await screen.findByText("Recent activity")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Assigned grievances/ })).toHaveTextContent("4");
  expect(screen.getByRole("button", { name: "NS-000010" })).toBeInTheDocument();
  expect(screen.queryByText("Priority grievances")).toBeNull();
  expect(screen.queryByText("Pending inspections")).toBeNull();
  expect(map).not.toHaveBeenCalled();
});
