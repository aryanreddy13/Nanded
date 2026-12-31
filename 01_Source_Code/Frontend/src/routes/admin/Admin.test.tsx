import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { Admin } from "./Admin";

const SUPERVISOR: client.OfficerSession = { token: "tok", officer_id: "SUPERVISOR", name: "Supervisor, Nanded District", department_id: "SUPERVISOR", level: 2 };

beforeEach(() => {
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
  vi.spyOn(client.api, "queue").mockResolvedValue([]);
  vi.spyOn(client.api, "accounts").mockResolvedValue([{ account_id: "SUPERVISOR", login_id: "D001", name: "Supervisor, Nanded District", supervisor: true }, { account_id: "D001", login_id: "D002", name: "Public Works Department", supervisor: false }]);
  vi.spyOn(client.api, "unidentified").mockResolvedValue([]);
  vi.spyOn(client.api, "assessmentRequests").mockResolvedValue([]);
  vi.spyOn(client.api, "proposals").mockResolvedValue([]);
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([]);
  vi.spyOn(client.api, "incidents").mockResolvedValue([]);
  vi.spyOn(client.api, "alerts").mockResolvedValue([]);
  vi.spyOn(client.api, "workload").mockResolvedValue([]);
  vi.spyOn(client.api, "newTasks").mockResolvedValue({ latest: 0, tasks: [] });
  vi.spyOn(client.api, "officerOverview").mockResolvedValue({
    officer: { officer_id: "SUPERVISOR", name: "Supervisor, Nanded District", department_id: "SUPERVISOR", department_name: "Supervisor", level: 2, role: "Supervisor", jurisdiction_talukas: ["Nanded"] },
    counts: { assigned_grievances: 0, new_attention: 0, pending_tasks: 0, in_progress_tasks: 0, blocked_tasks: 0, overdue_tasks: 0, awaiting_citizen_response: 0, awaiting_verification: 0, pending_inspections: 0 },
    priority_queue: [], recent_activity: [],
  });
});
afterEach(() => { act(() => client.session.clear()); vi.restoreAllMocks(); });

test("the console asks for a login and loads no case data before it", async () => {
  vi.spyOn(client.api, "login").mockImplementation(async () => { client.session.set(SUPERVISOR); return SUPERVISOR; });
  render(<Admin />);
  expect(screen.queryByRole("navigation", { name: /admin sections/i })).not.toBeInTheDocument();
  expect(client.api.queue).not.toHaveBeenCalled();

  await userEvent.type(screen.getByLabelText("Login ID"), "d002");
  expect(await screen.findByText("Public Works Department")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Password"), "secret-pw");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(client.api.login).toHaveBeenCalledWith("D001", "secret-pw");
  expect(await screen.findByRole("navigation", { name: /admin sections/i })).toBeInTheDocument();
  expect(screen.getAllByText(/Supervisor, Nanded District/).length).toBeGreaterThan(0);

  await userEvent.click(screen.getByRole("button", { name: "Log out" }));
  expect(screen.getByRole("button", { name: "Log in" })).toBeInTheDocument();
});

test("a refused login shows the reason", async () => {
  vi.spyOn(client.api, "login").mockRejectedValue(new client.ApiError(401, "wrong department or password"));
  render(<Admin />);
  await userEvent.type(screen.getByLabelText("Login ID"), "d002");
  expect(await screen.findByText("Public Works Department")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Password"), "nope");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("wrong department or password");
});

test("Admin deduplicates the Emergency flags count", async () => {
  client.session.set(SUPERVISOR);
  vi.spyOn(client.api, "queue").mockResolvedValue([
    {
      grievance_id: "NS-000001", category_id: "C011", department_id: "D004", officer_id: null, taluka: "Loha",
      priority: "HIGH", priority_score: 0.5, status: "SUBMITTED", summary_en: "Chest pain", sentiment: "distressed",
      sensitive: false, emergency: true, policy_reason: null, confidence: { value: 0.9, label: "recommendation" },
      submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z",
    },
  ]);
  vi.spyOn(client.api, "alerts").mockResolvedValue([
    { id: 1, kind: "emergency", grievance_id: "NS-000001", tier: "Critical", checkpoint: null, acknowledged_by: null, message: "Emergency 108/112", created_at: "2026-12-01T10:00:00Z" },
  ]);
  render(<Admin />);
  await userEvent.click(await screen.findByRole("button", { name: /^Grievances/i }));
  expect(await screen.findByRole("button", { name: "NS-000001" })).toBeInTheDocument();
  expect(screen.getByText("Emergency flags").parentElement).toHaveTextContent("1");
});

test("switching domain ends the login, since the other domain has its own departments", async () => {
  client.session.set(SUPERVISOR);
  const switchSpy = vi.spyOn(client.api, "switchDomain").mockResolvedValue({ domain: "college", categories: 15 });
  render(<Admin />);
  await userEvent.click(screen.getByRole("button", { name: "College" }));
  expect(switchSpy).toHaveBeenCalledWith("college");
  expect(await screen.findByRole("button", { name: "Log in" })).toBeInTheDocument();
  expect(screen.getByRole("status")).toHaveTextContent(/college/i);
});

test("a department has the overview, its cases, tasks and questions, and nothing else", async () => {
  client.session.set({ ...SUPERVISOR, officer_id: "D001", name: "Public Works Department", department_id: "D001", level: 1 });
  render(<Admin />);
  const nav = screen.getByRole("navigation", { name: /admin sections/i });
  expect([...nav.querySelectorAll("button")].map((b) => b.textContent)).toEqual(["Overview", "Our cases", "Our tasks", "Is this ours?"]);
  await screen.findByText("Recent activity");
  for (const load of [client.api.reviewQueue, client.api.incidents, client.api.alerts, client.api.unidentified]) expect(load).not.toHaveBeenCalled();
});

test("a department cannot switch domain", () => {
  client.session.set({ ...SUPERVISOR, officer_id: "D001", name: "Public Works Department", department_id: "D001", level: 1 });
  render(<Admin />);
  expect(screen.getByRole("button", { name: "College" })).toBeDisabled();
});

test("the login ID says at once whose account it is, and an unknown one is refused without asking the server", async () => {
  const login = vi.spyOn(client.api, "login");
  render(<Admin />);
  await userEvent.type(screen.getByLabelText("Login ID"), "D001");
  expect(await screen.findByText("Supervisor, Nanded District")).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Login ID"), "9");
  await userEvent.type(screen.getByLabelText("Password"), "secret-pw");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("no login with this ID");
  expect(login).not.toHaveBeenCalled();
});
