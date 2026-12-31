import { act, fireEvent, screen, waitFor, within } from "@testing-library/react-native";
import { OfficerScreen } from "../src/components/officer/OfficerScreen";
import { officer } from "../src/lib/officer";
import { staff } from "../src/lib/staff";
import type { GrievanceDetail } from "../../frontend/src/api/types";
import { show } from "./helpers";

const g: GrievanceDetail = {
  grievance_id: "NS-000001", status: "IN_PROGRESS", category_id: "C001", department_id: "D001", officer_id: "D001", taluka: "Loha", description: "Pothole near the bus stand", summary_en: null, priority: "HIGH",
  priority_score: { value: 0.5, label: "recommendation" }, sensitive: false, submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [],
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

test("the supervisor sees every case, first the ones without a department", async () => {
  const [row] = await staff.queue();
  jest.mocked(staff.queue).mockResolvedValue([{ ...row, officer_id: "D001" }, { ...row, grievance_id: "NS-000002", officer_id: null, status: "HUMAN_REVIEW", due_at: "2027-01-02T10:00:00Z" }]);
  login("SUPERVISOR", 2);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  expect((await screen.findAllByRole("button", { name: /^Open NS/ })).map((b) => b.props.accessibilityLabel)).toEqual(["Open NS-000002", "Open NS-000001"]);
  expect(screen.queryByRole("button", { name: "Sections" })).toBeNull();
  expect(screen.getByText(/reviews.*are on the website/)).toBeOnTheScreen();
  expect(screen.queryAllByTestId(/^planet-|^solar$/)).toHaveLength(0);
});

test("a department that accepted can submit the final report", async () => {
  jest.mocked(staff.grievance).mockResolvedValue({ ...g, status: "ASSIGNED" });
  login("D001", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  expect(await screen.findByText("Our cases")).toBeOnTheScreen();
  expect(screen.queryByRole("button", { name: "Sections" })).toBeNull();
  await openCase();
  expect(await screen.findByRole("button", { name: "Submit the final report" })).toBeOnTheScreen();
  for (const gone of ["Acknowledge", "Start the work", "Give the work", "Start work", "Reassign"]) expect(screen.queryByRole("button", { name: gone })).toBeNull();
});

test("a department that only helps with a case is told who submits its report", async () => {
  login("D002", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  expect(await screen.findByText(/Only the department of the case/)).toBeOnTheScreen();
  expect(screen.queryByLabelText("What was done")).toBeNull();
});

test("the department of the case reports the repair", async () => {
  login("D001", 1);
  const report = jest.spyOn(staff, "closureReport").mockResolvedValue({ grievance_id: "NS-000001", status: "PROVISIONALLY_CLOSED", outcome: "provisionally_closed", red_flags: [], reused: [], rule_id: "OK" });
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  expect(await screen.findByText(/at least 5 characters/)).toBeOnTheScreen(); // says why the button is grey
  await fireEvent.changeText(await screen.findByLabelText("What was done"), "Filled the pothole");
  expect(screen.queryByText(/at least 5 characters/)).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Submit the final report" }));
  expect(report).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ officer_id: "D001", action_text: "Filled the pothole", photos: [] }));
  expect(await screen.findByText(/Sent to the citizen for approval/)).toBeOnTheScreen();
});

test("new work is announced", async () => {
  login("D001", 1);
  jest.mocked(staff.newTasks).mockResolvedValue({ latest: 5, tasks: [{ id: 5, kind: "assigned", grievance_id: "NS-000001", at: "" }] });
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  const box = await screen.findByTestId("new-work");
  expect(within(box).getByText("New work for you")).toBeOnTheScreen();
});

test("words added by a citizen are announced as such", async () => {
  login("D001", 1);
  jest.mocked(staff.newTasks).mockResolvedValue({ latest: 6, tasks: [{ id: 6, kind: "citizen_update", grievance_id: "NS-000001", at: "" }] });
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  const box = await screen.findByTestId("new-work");
  expect(within(box).getByText("News from citizens")).toBeOnTheScreen();
  expect(within(box).getByText("The citizen added something:")).toBeOnTheScreen();
});

const waiting = { waiting: true, assigned_at: null, accepted_at: null, supervisor_decides: false, can: ["accept", "transfer"], max_transfers: 3, accept_by: "2026-12-02T10:00:00Z", moves: [],
  ranking: [{ department_id: "D001", department_name: "Public Works", category_id: "C001", work: "Roads", score: 81, reasons: ["the kind of problem"] }] } as unknown as NonNullable<GrievanceDetail["handover"]>;
const places = [
  { department_id: "D001", name: "Public Works", has_it: true, any_work: false, works: [{ category_id: "C001", name: "Potholes", confidential: false }] },
  { department_id: "D002", name: "Water Supply", has_it: false, any_work: false, works: [{ category_id: "C003", name: "Leak", confidential: false }, { category_id: "C004", name: "No water", confidential: false }] },
];

test("a new case is accepted first, and only then reported on", async () => {
  jest.mocked(staff.grievance).mockResolvedValue({ ...g, status: "ASSIGNED", handover: waiting });
  const accept = jest.spyOn(staff, "accept").mockResolvedValue({ status: "IN_PROGRESS" });
  login("D001", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  expect(screen.queryByRole("button", { name: "Submit the final report" })).toBeNull();
  await fireEvent.press(await screen.findByRole("button", { name: "Accept" }));
  expect(accept).toHaveBeenCalledWith("NS-000001");
  expect(await screen.findByText(/^Accepted/)).toBeOnTheScreen();
});

test("a transfer names the department, the type of problem and a reason", async () => {
  jest.mocked(staff.grievance).mockResolvedValue({ ...g, status: "ASSIGNED", handover: waiting });
  jest.spyOn(staff, "places").mockResolvedValue(places);
  const transfer = jest.spyOn(staff, "transfer").mockResolvedValue({ state: "asked", why: "the case is confidential" });
  login("D001", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  await fireEvent.press(await screen.findByRole("button", { name: "Transfer to another department" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Choose a department" }));
  expect(screen.queryByText("Public Works", { exact: true })).toBeNull(); // not to itself
  await fireEvent.press(screen.getByText("Water Supply"));
  await fireEvent.press(screen.getByRole("button", { name: "Choose the type of problem" }));
  await fireEvent.press(screen.getByText("Leak"));
  await fireEvent.changeText(screen.getByLabelText("Why does it belong there?"), "A pipe is leaking");
  await fireEvent.press(screen.getByRole("button", { name: "Transfer" }));
  expect(transfer).toHaveBeenCalledWith("NS-000001", { department_id: "D002", category_id: "C003", reason: "A pipe is leaking" });
  expect(await screen.findByText(/The supervisor decides now: the case is confidential/)).toBeOnTheScreen();
});

test("the supervisor chooses the department, starting from the recommendation", async () => {
  jest.mocked(staff.grievance).mockResolvedValue({ ...g, status: "HUMAN_REVIEW", officer_id: null, handover: { ...waiting, waiting: false, can: ["place"] } });
  jest.spyOn(staff, "places").mockResolvedValue(places);
  const assign = jest.spyOn(staff, "assign").mockResolvedValue({ status: "ASSIGNED" });
  login("SUPERVISOR", 2);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  expect(await screen.findByText(/recommendation/)).toBeOnTheScreen();
  await fireEvent.press(await screen.findByRole("button", { name: "Choose the department" }));
  expect(await screen.findByRole("button", { name: "Public Works" })).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Send" }));
  expect(assign).toHaveBeenCalledWith("NS-000001", { department_id: "D001", category_id: "C001" });
});

test("the list shows how many people reported a case, sorts by them, and keeps personal help on top", async () => {
  const [row] = await staff.queue();
  jest.mocked(staff.queue).mockResolvedValue([{ ...row, people: 47 }, { ...row, grievance_id: "NS-000002", people: 1, link_kind: "help", main_case_id: "NS-000001" }]);
  login("D001", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  expect(await screen.findByText("47 people reported this")).toBeOnTheScreen();
  expect(screen.getByText("Needs help personally, near NS-000001")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Most people first" }));
  await waitFor(() => expect(staff.queue).toHaveBeenLastCalledWith("people"));
  expect(screen.getAllByRole("button", { name: /^Open NS/ }).map((b) => b.props.accessibilityLabel)).toEqual(["Open NS-000002", "Open NS-000001"]);
});

test("the department answers a citizen who says that it is urgent", async () => {
  jest.mocked(staff.grievance).mockResolvedValue({ ...g, people: 1, citizen_updates: [{ id: 7, kind: "urgent", reason: "worse", text: "Water is in the house", language: "en", at: "2026-12-30T08:00:00Z", from_follower: false,
    urgent: true, emergency: false, reply_by: "2026-12-30T12:00:00Z", late: false, answer: null, answered_at: null, answered_by: null, photos: [] }] });
  const answer = jest.spyOn(staff, "answerUpdate").mockResolvedValue({ id: 7 });
  login("D001", 1);
  await show(<OfficerScreen onLogOut={jest.fn()} />);
  await openCase();
  expect(screen.getByText("Citizen says urgent: it got worse")).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText("Answer to the citizen"), "A team is on the way");
  await fireEvent.press(screen.getByRole("button", { name: "Send answer" }));
  expect(answer).toHaveBeenCalledWith("NS-000001", 7, "A team is on the way");
});
