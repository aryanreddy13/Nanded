import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { timeLeft } from "../../utils/countdown";
import { AssessmentRequests } from "./AssessmentRequests";
import { Unidentified } from "./Unidentified";

const guess = (id: string, name: string, score: number): client.Guess => ({ department_id: id, department_name: name, category_id: "", work: "", score, reasons: ["earlier cases"] });
const said = (id: string, name: string, more: Partial<client.Assessment> = {}): client.Assessment => ({ department_id: id, name, question: "Yours?", asked_at: "2026-12-30T08:00:00Z", due_at: "2100-01-01T00:00:00Z", answered_at: null, verdict: null, finding: null, evidence: null, action: null, after: [], ...more });
const row = (more: Partial<client.Unidentified> = {}): client.Unidentified => ({
  grievance_id: "NS-000009", kind: "unidentified", cause: "low_confidence", reason: "x", since: "2026-12-30T08:00:00Z", status: "HUMAN_REVIEW", text: "Something smells near the canal", english: null, summary_en: null, language: "en",
  taluka: "Loha", locality: "Canal road", category_id: null, category_name: null, priority: "HIGH", urgency: "high", emergency: true, confidential: false, submitted_at: "2026-12-30T07:00:00Z", due_at: "2027-01-05T07:00:00Z",
  department_id: null, department_name: null, guesses: [guess("D002", "Water Supply", 34), guess("D003", "Sanitation", 31)], label: "recommendation", confidence: 0.41, asked: null,
  first_response: { due_at: "2100-01-01T00:00:00Z", responded_at: null, status: "waiting" }, processing: [], assessments: { asked: [], recommended: null }, asked_citizen: [], next_steps: ["emergency", "ask_departments", "ask_citizen"], ...more,
});
beforeEach(() => {
  vi.spyOn(client.api, "proposals").mockResolvedValue([]);
  vi.spyOn(client.api, "accounts").mockResolvedValue([{ account_id: "D001", login_id: "D002", name: "Public Works", supervisor: false }]);
  vi.spyOn(client.api, "places").mockResolvedValue([["D002", "Water Supply"], ["D003", "Sanitation"], ["D001", "Public Works"]].map(([department_id, name]) => ({ department_id, name, has_it: false, any_work: false, works: [{ category_id: `C-${department_id}`, name: `${name} work`, confidential: false }] })));
});
afterEach(() => vi.restoreAllMocks());

test("the supervisor sees why nobody has it, the risk, the guesses and the time left", async () => {
  vi.spyOn(client.api, "unidentified").mockResolvedValue([row()]);
  render(<Unidentified onOpen={() => {}} onChanged={() => {}} />);
  expect(screen.getByRole("heading", { name: "Uncategorised Complaints – Supervisor Review" })).toBeInTheDocument();
  expect(await screen.findByText("Something smells near the canal")).toBeInTheDocument();
  for (const text of [/Canal road, Loha/, /AI is not sure enough/, /Safety risk/, /41% sure/, /days left/, /Ask the possible departments/]) expect(screen.getByText(text)).toBeInTheDocument();
  expect(screen.getByText("Water Supply")).toBeInTheDocument(); expect(screen.getByText("Sanitation")).toBeInTheDocument();
});

test("several departments are asked at the same time", async () => {
  vi.spyOn(client.api, "unidentified").mockResolvedValue([row()]);
  const ask = vi.spyOn(client.api, "askDepartments").mockResolvedValue({ asked: [], recommended: null }), onChanged = vi.fn();
  render(<Unidentified onOpen={() => {}} onChanged={onChanged} />);
  await userEvent.click(await screen.findByRole("button", { name: "Ask departments" }));
  await userEvent.click(await screen.findByLabelText("Public Works"));
  await userEvent.click(screen.getByRole("button", { name: "Ask 3 departments" }));
  expect(ask).toHaveBeenCalledWith("NS-000009", { department_ids: ["D002", "D003", "D001"], question: expect.stringContaining("Is this your work?") });
  expect(await screen.findByRole("status")).toHaveTextContent("the departments were asked"); expect(onChanged).toHaveBeenCalled();
});

test("each answer stands for itself, a disagreement is said, and the supervisor names the owner and the helper", async () => {
  vi.spyOn(client.api, "unidentified").mockResolvedValue([row({ assessments: {
    asked: [said("D002", "Water Supply", { verdict: "owner", finding: "A pipe is broken", evidence: "Site visit", answered_at: "2026-12-30T09:00:00Z" }), said("D003", "Sanitation", { verdict: "part", finding: "We can clean", answered_at: "2026-12-30T09:10:00Z" }), said("D001", "Public Works")],
    recommended: { primary: "D002", secondary: ["D003"], after: [], disagreement: true, reason: "2 departments claim it", label: "recommendation" } } })]);
  const assign = vi.spyOn(client.api, "assign").mockResolvedValue({ department_id: "D002", status: "ASSIGNED" });
  render(<Unidentified onOpen={() => {}} onChanged={() => {}} />);
  const answers = (await screen.findByText("What the departments say")).parentElement!;
  expect(within(answers).getByText("A pipe is broken")).toBeInTheDocument(); expect(within(answers).getByText("We can clean")).toBeInTheDocument();
  expect(within(answers).getByText(/No answer yet/)).toBeInTheDocument(); expect(within(answers).getByText(/do not agree/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Choose the department" }));
  await screen.findByRole("option", { name: "Water Supply" });
  expect(screen.getByRole("combobox", { name: "Department" })).toHaveValue("D002");
  await userEvent.type(screen.getByLabelText("What it has to do"), "Clean the road");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(assign).toHaveBeenCalledWith("NS-000009", { department_id: "D002", category_id: "C-D002", secondary: [{ department_id: "D003", category_id: "C-D003", description: "Clean the road", after_primary: false }] });
});

test("the supervisor asks the citizen, and is told that the question is public", async () => {
  vi.spyOn(client.api, "unidentified").mockResolvedValue([row()]);
  const ask = vi.spyOn(client.api, "askCitizen").mockResolvedValue({ id: 1 });
  render(<Unidentified onOpen={() => {}} onChanged={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Ask the citizen" }));
  expect(screen.getByText(/Everybody with the complaint number can read/)).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Question to the citizen"), "Which bridge is it?");
  await userEvent.click(screen.getByRole("button", { name: "Ask the citizen" }));
  expect(ask).toHaveBeenCalledWith("NS-000009", "Which bridge is it?");
});

test("a department answers for itself and may name who must go first", async () => {
  vi.spyOn(client.api, "assessmentRequests").mockResolvedValue([{ ...said("D002", "Water Supply"), grievance_id: "NS-000009", text: "Something smells", english: null, taluka: "Loha", locality: null, emergency: false, submitted_at: "2026-12-30T07:00:00Z" }]);
  const assess = vi.spyOn(client.api, "assess").mockResolvedValue({ answered: true });
  render(<AssessmentRequests me="D002" onChanged={() => {}} />);
  await userEvent.click(await screen.findByLabelText("We can do a part of it"));
  await userEvent.type(screen.getByLabelText("What you found, or why"), "The drain is ours");
  await userEvent.selectOptions(screen.getByLabelText(/Must another department/), "D001");
  await userEvent.click(screen.getByRole("button", { name: "Send the answer" }));
  expect(assess).toHaveBeenCalledWith("NS-000009", { verdict: "part", finding: "The drain is ours", evidence: "", action: "", after: ["D001"] });
  expect(await screen.findByRole("status")).toHaveTextContent("sent to the supervisor");
});

test("the time left is counted in hours, and a missed limit is said", () => {
  const now = Date.parse("2026-12-30T08:00:00Z");
  expect(timeLeft("2026-12-30T11:20:00Z", now)).toEqual({ text: "3 h 20 min left", late: false });
  expect(timeLeft("2026-12-30T07:15:00Z", now)).toEqual({ text: "45 min late", late: true });
});
