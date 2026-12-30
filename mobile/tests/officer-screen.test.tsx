import { act, fireEvent, screen, within } from "@testing-library/react-native";
import { OfficerScreen } from "../src/components/officer/OfficerScreen";
import { officer } from "../src/lib/officer";
import { staff } from "../src/lib/staff";
import type { GrievanceDetail } from "../../frontend/src/api/types";
import { show } from "./helpers";

const g: GrievanceDetail = {
  grievance_id: "NS-000001", status: "IN_PROGRESS", category_id: "C001", department_id: "D001", officer_id: "D001-O2", taluka: "Loha", description: "Pothole near the bus stand", summary_en: null, priority: "HIGH",
  priority_score: { value: 0.5, label: "recommendation" }, sensitive: false, submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [], acknowledged: [{ officer_id: "D001-O2", at: "2026-12-01T11:00:00Z" }],
};

const login = (id: string, level: number) => officer.set({ token: "tok", officer_id: id, name: "Asha", department_id: "D001", level });
beforeEach(() => {
  for (const k of Object.keys(staff) as (keyof typeof staff)[]) jest.spyOn(staff, k).mockRejectedValue(new Error("not set up") as never);
  jest.spyOn(staff, "grievance").mockResolvedValue(g);
  jest.spyOn(staff, "closureReports").mockResolvedValue({ waiting: false, reports: [] });
  jest.spyOn(staff, "queue").mockResolvedValue([{ grievance_id: "NS-000001", category_id: "C001", category_name: "Potholes", department_id: "D001", officer_id: null, taluka: "Loha", priority: "HIGH", priority_score: 0.5, status: "IN_PROGRESS",
    summary_en: "A pothole", sentiment: null, sensitive: false, policy_reason: null, confidence: { value: null, label: "" }, submitted_at: "", due_at: "2026-12-02T10:00:00Z" }]);
  jest.spyOn(staff, "newTasks").mockResolvedValue({ latest: 0, tasks: [] });
});
afterEach(async () => { await act(() => officer.clear()); jest.restoreAllMocks(); });

async function openCase() {
  await fireEvent.press(await screen.findByRole("button", { name: "Open NS-000001" }));
  await screen.findByText("Pothole near the bus stand");
}

test("a supervisor gets the same screen: the own cases and nothing of the supervision", async () => {
  const [row] = await staff.queue();
  jest.mocked(staff.queue).mockResolvedValue([{ ...row, officer_id: "D001-O2" }, { ...row, grievance_id: "NS-000002", officer_id: "D001-O1" }]);
  login("D001-O1", 2);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  expect(await screen.findByRole("button", { name: "Open NS-000002" })).toBeOnTheScreen();
  expect(screen.queryByRole("button", { name: "Open NS-000001" })).toBeNull(); // somebody else's
  expect(screen.queryByRole("button", { name: "Sections" })).toBeNull();
  expect(screen.getByText(/Supervisor work.*is on the website/)).toBeOnTheScreen();
  expect(screen.queryAllByTestId(/^planet-|^solar$/)).toHaveLength(0);
});

test("an ordinary officer can only submit the final report", async () => {
  jest.mocked(staff.grievance).mockResolvedValue({ ...g, status: "ASSIGNED", acknowledged: [] });
  login("D001-O2", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  expect(await screen.findByText("My cases")).toBeOnTheScreen();
  expect(screen.queryByRole("button", { name: "Sections" })).toBeNull();
  await openCase();
  expect(await screen.findByRole("button", { name: "Submit the final report" })).toBeOnTheScreen();
  for (const gone of ["Acknowledge", "Start the work", "Give the work", "Start work", "Reassign"]) expect(screen.queryByRole("button", { name: gone })).toBeNull();
});

test("whoever only helps with a case is told who submits its report", async () => {
  login("D001-O3", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  expect(await screen.findByText(/Only D001-O2, the assigned officer/)).toBeOnTheScreen();
  expect(screen.queryByLabelText("What was done")).toBeNull();
});

test("the officer of the case reports the repair", async () => {
  login("D001-O2", 1);
  const report = jest.spyOn(staff, "closureReport").mockResolvedValue({ grievance_id: "NS-000001", status: "PROVISIONALLY_CLOSED", outcome: "provisionally_closed", red_flags: [], reused: [], rule_id: "OK" });
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  expect(await screen.findByText(/at least 5 characters/)).toBeOnTheScreen(); // says why the button is grey
  await fireEvent.changeText(await screen.findByLabelText("What was done"), "Filled the pothole");
  expect(screen.queryByText(/at least 5 characters/)).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Submit the final report" }));
  expect(report).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ officer_id: "D001-O2", action_text: "Filled the pothole", photos: [] }));
  expect(await screen.findByText(/Sent to the citizen for approval/)).toBeOnTheScreen();
});

test("new work is announced", async () => {
  login("D001-O2", 1);
  jest.mocked(staff.newTasks).mockResolvedValue({ latest: 5, tasks: [{ id: 5, kind: "assigned", grievance_id: "NS-000001", at: "" }] });
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  const box = await screen.findByTestId("new-work");
  expect(within(box).getByText("New work for you")).toBeOnTheScreen();
});

