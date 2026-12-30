import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, vi } from "vitest";
import { ApiError, api, type DepartmentTask, type TaskBoard, type TaskResult } from "../../api/client";
import { DepartmentTasks } from "./DepartmentTasks";
import { Departments } from "./Departments";

const ID = "NS-000009";
const name = (en: string) => ({ en, hi: en, mr: en });
const task = (number: number, department: string, status: string, more: Partial<DepartmentTask> = {}): DepartmentTask => ({
  id: `${ID}-T${number}`, grievance_id: ID, number, category_id: "C001", work: "Work", department_id: `D00${number}`, department_name: name(department),
  officer_id: `D00${number}-O1`, officer_name: "Officer", description: `Do part ${number}`, status, mandatory: true, primary: number === 1, version: 3,
  created_at: "2026-12-01T10:00:00Z", due_at: "2026-12-05T10:00:00Z", overdue: false, started_at: null, completed_at: null, escalated_to: null, escalated_at: null,
  escalation_reason: null, case_status: "IN_PROGRESS", priority: "HIGH", waiting_for: [], wave: 0, after: [], relevance: null, policy_department: null,
  transfers: [], can: [], history: [], ...more,
});
const water = task(1, "Water Supply", "IN_PROGRESS", { can: ["complete", "transfer"] });
const road = task(3, "Public Works", "BLOCKED", { after: [water.id], waiting_for: [{ id: water.id, department_id: "D001", department_name: name("Water Supply"), status: "IN_PROGRESS" }] });
const board = (tasks: DepartmentTask[], more: Partial<TaskBoard> = {}): TaskBoard => ({
  grievance_id: ID, case_status: "IN_PROGRESS", department_id: "D001", tasks, open_mandatory: tasks.filter((x) => x.status !== "COMPLETED").map((x) => x.id), ready_to_close: false, can_plan: false,
  departments: [{ department_id: "D001", name: "Water Supply" }, { department_id: "D002", name: "Electricity" }, { department_id: "D003", name: "Public Works" }], ...more,
});
const result = (b: TaskBoard, outcome: string): TaskResult => ({ ...b, outcome, repeated: false });
const show = (supervisor = false) => { const onChanged = vi.fn(); render(<DepartmentTasks id={ID} supervisor={supervisor} onChanged={onChanged} />); return onChanged; };
afterEach(() => vi.restoreAllMocks());

test("a blocked task names the department it waits for, in the list and in the picture", async () => {
  vi.spyOn(api, "taskBoard").mockResolvedValue(board([water, road]));
  show(true);
  expect(await screen.findByText("Waiting for Water Supply (task 1)")).toBeInTheDocument();
  expect(screen.getByRole("img", { name: /3 Public Works: Waiting, Waiting for Water Supply/ })).toBeInTheDocument();
  expect(screen.getByTestId("arrow-1-3")).toBeInTheDocument();
  expect(screen.getByText("The case stays open until 2 more mandatory tasks are completed.")).toBeInTheDocument();
});

test("a stopped hand-over says who decides now, and the history stays readable", async () => {
  vi.spyOn(api, "taskBoard").mockResolvedValue(board([water]));
  const looped = task(1, "Water Supply", "ESCALATED", { escalated_to: "D020-O1", escalation_reason: "handed back without progress", transfers: [
    { id: 1, from_department_id: "D001", to_department_id: "D002", from_officer_id: null, to_officer_id: null, reason: "Cable", findings: null, progress: false, outcome: "moved", by: "D001-O1", at: "2026-12-02T10:00:00Z" },
    { id: 2, from_department_id: "D002", to_department_id: "D001", from_officer_id: null, to_officer_id: null, reason: "Pipe", findings: null, progress: false, outcome: "stopped", by: "D002-O1", at: "2026-12-02T11:00:00Z" }] });
  const send = vi.spyOn(api, "taskAction").mockResolvedValue(result(board([looped]), "escalated"));
  vi.spyOn(api, "taskAssignees").mockResolvedValue([]);
  const onChanged = show();
  await userEvent.click(await screen.findByRole("button", { name: "Hand to another department" }));
  await userEvent.selectOptions(screen.getByLabelText("Department"), "D002");
  await userEvent.type(screen.getByLabelText("Why it belongs there"), "It is a cable");
  await userEvent.click(screen.getByRole("button", { name: "Hand to another department" }));
  expect(await screen.findByRole("status")).toHaveTextContent("Not handed over: this task was handed back without progress. D020-O1 was asked to decide who does it.");
  expect(send).toHaveBeenCalledWith(water.id, "transfer", { request_id: expect.stringMatching(/^[0-9a-f]{32}$/), version: 3, to_department_id: "D002", officer_id: null, reason: "It is a cable", findings: null, finding: null });
  expect(screen.getByText("Hand-overs (2)")).toBeInTheDocument();
  expect(screen.getByText("Electricity to Water Supply")).toBeInTheDocument();
  expect(onChanged).toHaveBeenCalledTimes(1);
});

test("a finding names its kind, a photo is sent as a file, and a remark is said to be only that", async () => {
  vi.spyOn(api, "taskBoard").mockResolvedValue(board([{ ...water, can: ["progress"] }], { finding_kinds: ["cause", "location"] }));
  const b = board([{ ...water, can: ["progress"], history: [{ kind: "progress", from: null, to: null, actor: "HUMAN", by: "D001-O1", note: "photo", progress: true, photo: 7, at: "2026-12-02T10:00:00Z" }] }], { finding_kinds: ["cause", "location"] });
  const send = vi.spyOn(api, "taskAction").mockResolvedValue(result(b, "noted"));
  const photo = vi.spyOn(api, "taskPhoto").mockResolvedValue(result(b, "progress"));
  const read = vi.spyOn(api, "taskPhotoFile").mockRejectedValue(new Error("gone"));
  show();
  await userEvent.click(await screen.findByRole("button", { name: "Add a finding" }));
  await userEvent.type(screen.getByLabelText("What you found or did"), "The valve is rusted through");
  await userEvent.selectOptions(screen.getByLabelText("Kind of finding"), "cause");
  await userEvent.click(screen.getByRole("button", { name: "Add a finding" }));
  expect(await screen.findByRole("status")).toHaveTextContent("It does not count as something new");
  expect(send).toHaveBeenCalledWith(water.id, "progress", expect.objectContaining({ note: "The valve is rusted through", finding: "cause" }));
  await userEvent.click(screen.getByRole("button", { name: "Add a finding" }));
  await userEvent.type(screen.getByLabelText("What you found or did"), "Seen from the road");
  const file = new File(["x"], "site.png", { type: "image/png" });
  await userEvent.upload(screen.getByLabelText("Photo from the spot (optional)"), file);
  expect(screen.queryByLabelText("Kind of finding")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Add a finding" }));
  expect(await screen.findByText("The finding was saved.")).toBeInTheDocument();
  expect(photo).toHaveBeenCalledWith(water.id, expect.objectContaining({ version: 3, note: "Seen from the road", file }));
  expect(read).toHaveBeenCalledWith(water.id, 7);
});

test("the same change sent again after the network failed keeps its id", async () => {
  vi.spyOn(api, "taskBoard").mockResolvedValue(board([{ ...water, status: "READY", can: ["start"] }]));
  const send = vi.spyOn(api, "taskAction").mockRejectedValueOnce(new TypeError("offline")).mockResolvedValue(result(board([water]), "IN_PROGRESS"));
  show();
  await userEvent.click(await screen.findByRole("button", { name: "Start work" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/will not be done twice/);
  await userEvent.click(screen.getByRole("button", { name: "Start work" }));
  expect(await screen.findByRole("status")).toHaveTextContent("The work has started.");
  expect(send.mock.calls[0][2].request_id).toBe(send.mock.calls[1][2].request_id);
});

test("a change somebody else made first is shown, and the board is read again", async () => {
  const read = vi.spyOn(api, "taskBoard").mockResolvedValue(board([{ ...water, status: "READY", can: ["start"] }]));
  vi.spyOn(api, "taskAction").mockRejectedValue(new ApiError(409, { code: "changed", message: "somebody else changed this task" }));
  show();
  await userEvent.click(await screen.findByRole("button", { name: "Start work" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Somebody else changed this task");
  expect(read).toHaveBeenCalledTimes(2);
});

test("a supervisor changes the suggestion before anything is created", async () => {
  vi.spyOn(api, "taskBoard").mockResolvedValue(board([], { can_plan: true }));
  const kind = (category_id: string, department_name: string, work: string) => ({ category_id, department_id: "D", department_name, work, sla_days: 3 });
  vi.spyOn(api, "taskSuggestion").mockResolvedValue({ label: "recommendation", weights: {}, kinds: [kind("C009", "Electricity", "Streetlights")], departments: [
    { ...kind("C003", "Water Supply", "Repair the pipe"), score: 0.9, parts: { category: 0.45 }, primary: true, after: [] },
    { ...kind("C001", "Public Works", "Repair the road"), score: 0.5, parts: { asset: 0.3 }, primary: false, after: ["C003"] },
    { ...kind("C007", "Sanitation", "Clean the drain"), score: 0.4, parts: {}, primary: false, after: [] }] });
  const send = vi.spyOn(api, "planTasks").mockResolvedValue(result(board([water, road]), "created"));
  show();
  await userEvent.click(await screen.findByRole("button", { name: "Plan the departments" }));
  await userEvent.click(await screen.findByRole("button", { name: "Leave out Sanitation" }));
  await userEvent.selectOptions(screen.getByLabelText("Add other work"), "C009");
  await userEvent.click(screen.getByRole("button", { name: "Add" }));
  expect(send).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Create the tasks" }));
  await waitFor(() => expect(send).toHaveBeenCalled());
  expect(send.mock.calls[0][1]).toMatchObject({ seen: 0, tasks: [
    { key: "C003", category_id: "C003", after: [], mandatory: true }, { key: "C001", after: ["C003"] }, { key: "new-1", category_id: "C009", after: [] }] });
});

test("the supervisor sees the solar system for the primary department even on a case without sub-tasks", async () => {
  vi.spyOn(api, "taskBoard").mockResolvedValue(board([]));
  show(true);
  expect(await screen.findByRole("img", { name: /NS-000009\. 1 Water Supply/i })).toBeInTheDocument();
});

test("an officer gets the tasks in words, never the solar system", async () => {
  vi.spyOn(api, "taskBoard").mockResolvedValue(board([water, road]));
  show();
  expect(await screen.findByText("Waiting for Water Supply (task 1)")).toBeInTheDocument();
  expect(screen.queryByRole("img", { name: /NS-000009/ })).not.toBeInTheDocument();
  expect(screen.queryAllByTestId(/^planet-/)).toHaveLength(0);
});

test("an officer's case without tasks shows no empty box", async () => {
  const read = vi.spyOn(api, "taskBoard").mockResolvedValue(board([]));
  show();
  await waitFor(() => expect(read).toHaveBeenCalled());
  await waitFor(() => expect(screen.queryByRole("region", { name: "Department tasks" })).not.toBeInTheDocument());
});

test("the list of all tasks can show only what needs attention", async () => {
  vi.spyOn(api, "allTasks").mockResolvedValue([{ ...task(1, "Water Supply", "ESCALATED", { escalated_to: "D020-O1" }), transfers: 2 }, { ...road, transfers: 0 }]);
  const open = vi.fn();
  render(<Departments onOpen={open} officer="D003-O1" />);
  expect(await screen.findByText("Waiting for Water Supply")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Needs attention 1" }));
  expect(screen.queryByText("Public Works")).not.toBeInTheDocument();
  const row = within(screen.getByRole("listitem"));
  expect(row.getByText("Handed over 2 times")).toBeInTheDocument();
  await userEvent.click(row.getByRole("button", { name: ID }));
  expect(open).toHaveBeenCalledWith(ID);
});
