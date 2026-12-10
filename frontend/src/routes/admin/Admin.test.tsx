import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import { Admin } from "./Admin";

test("Admin sidebar navigates and Login as dropdown lists roster officers", async () => {
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
  vi.spyOn(client.api, "queue").mockResolvedValue([]);
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([]);
  vi.spyOn(client.api, "incidents").mockResolvedValue([]);
  vi.spyOn(client.api, "alerts").mockResolvedValue([]);
  vi.spyOn(client.api, "workload").mockResolvedValue([
    { officer_id: "D001-O1", name: "Ganesh Kulkarni (Demo)", department_id: "D001", level: 2, open: 1, max_load: 15 },
    { officer_id: "D001-O2", name: "Mahesh Gaikwad (Demo)", department_id: "D001", level: 1, open: 0, max_load: 10 },
  ]);

  render(<Admin />);
  const select = await screen.findByLabelText(/Login as \(demo login\)/i);
  expect(select).toBeInTheDocument();
  expect(await screen.findByText(/D001-O2 · Mahesh Gaikwad/)).toBeInTheDocument();
  await userEvent.selectOptions(select, "D001-O2");
  expect(client.userId.get()).toBe("D001-O2");

  expect(screen.getByRole("navigation", { name: /admin sections/i })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Settings" }));
  expect(screen.getAllByRole("button", { name: /college/i }).length).toBeGreaterThan(0);
});

test("Admin deduplicates Emergency flags count and provides sidebar header District | College toggle that resets login", async () => {
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
  vi.spyOn(client.api, "queue").mockResolvedValue([
    {
      grievance_id: "NS-000001", category_id: "C011", department_id: "D004", officer_id: null, taluka: "Loha",
      priority: "HIGH", priority_score: 0.5, status: "SUBMITTED", summary_en: "Chest pain", sentiment: "distressed",
      sensitive: false, emergency: true, policy_reason: null, confidence: { value: 0.9, label: "recommendation" },
      submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z",
    },
  ]);
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([]);
  vi.spyOn(client.api, "incidents").mockResolvedValue([]);
  vi.spyOn(client.api, "alerts").mockResolvedValue([
    { id: 1, kind: "emergency", grievance_id: "NS-000001", tier: "Critical", checkpoint: null, acknowledged_by: null, message: "Emergency 108/112", created_at: "2026-12-01T10:00:00Z" },
  ]);
  vi.spyOn(client.api, "workload")
    .mockResolvedValueOnce([{ officer_id: "D001-O1", name: "Ganesh (Demo)", department_id: "D001", level: 2, open: 1, max_load: 15 }])
    .mockResolvedValue([{ officer_id: "D101-O1", name: "Hostel Warden (Demo)", department_id: "D101", level: 2, open: 0, max_load: 15 }]);
  const switchSpy = vi.spyOn(client.api, "switchDomain").mockResolvedValue({ domain: "college", categories: 15 });

  render(<Admin />);
  const emgLabel = await screen.findByText("Emergency flags");
  expect(emgLabel.parentElement).toHaveTextContent("1");

  const collegeToggle = screen.getByRole("button", { name: "College" });
  await userEvent.click(collegeToggle);
  expect(switchSpy).toHaveBeenCalledWith("college");
  expect(await screen.findByText(/D101-O1 · Hostel Warden/)).toBeInTheDocument();
  expect(client.userId.get()).toBe("D101-O1");
});

test("Admin Settings shows Demo Controls only when DEMO_MODE is true", async () => {
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district", demo_mode: true });
  vi.spyOn(client.api, "queue").mockResolvedValue([]);
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([]);
  vi.spyOn(client.api, "incidents").mockResolvedValue([]);
  vi.spyOn(client.api, "alerts").mockResolvedValue([]);
  vi.spyOn(client.api, "workload").mockResolvedValue([
    { officer_id: "D001-O1", name: "Ganesh (Demo)", department_id: "D001", level: 2, open: 1, max_load: 15 },
  ]);
  const tickSpy = vi.spyOn(client.api, "watchdogTick").mockResolvedValue({
    reminders: 1, workload_suggestions: 1, escalations: 0, checked: 5, finalised: 0, clock: "2026-12-10T10:00:00Z",
  });

  render(<Admin />);
  await userEvent.click(screen.getByRole("button", { name: "Settings" }));
  expect(await screen.findByText(/Demo Controls/i)).toBeInTheDocument();
  expect(screen.getByLabelText("Reset clip state")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Advance clock +6 h" }));
  expect(tickSpy).toHaveBeenCalledWith(6);
  await userEvent.click(screen.getByRole("button", { name: "+1 day" }));
  expect(tickSpy).toHaveBeenCalledWith(24);
});
