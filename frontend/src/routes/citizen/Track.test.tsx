import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { LangPicker } from "../../components/LangPicker";
import { Track } from "./Track";

beforeEach(() => {
  sessionStorage.clear();
  vi.spyOn(client.api, "confirmCode").mockResolvedValue({ needed: false });
});
afterEach(() => vi.restoreAllMocks());

const detail = (sensitive: boolean): client.GrievanceDetail => ({
  grievance_id: "NS-000002", status: "PROVISIONALLY_CLOSED", category_id: "C017", department_id: "D017",
  officer_id: "D017-O1", taluka: "Nanded", description: "", summary_en: null, priority: "HIGH",
  priority_score: { value: 0.5, label: "recommendation" }, sensitive,
  submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [],
});

async function open(sensitive: boolean) {
  vi.spyOn(client.api, "grievance").mockResolvedValue(detail(sensitive));
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
}

test("a Shield Mode citizen confirms with the private case code", async () => {
  const confirm = vi.spyOn(client.api, "confirmResolution").mockResolvedValue({ grievance_id: "NS-000002", status: "CLOSED" });
  await open(true);
  await userEvent.type(await screen.findByLabelText(/case code/i), " code-123 ");
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  await userEvent.click(await screen.findByRole("button", { name: "Approve the work" }));
  expect(confirm).toHaveBeenCalledWith("NS-000002", { case_token: "code-123" });
});

test("a Shield Mode citizen disputes with the private case code", async () => {
  const dispute = vi.spyOn(client.api, "disputeResolution").mockResolvedValue({ grievance_id: "NS-000002", status: "REOPENED" });
  await open(true);
  await userEvent.type(await screen.findByLabelText(/case code/i), "code-123");
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  await userEvent.click(await screen.findByRole("button", { name: "Disapprove the work" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/what is not fixed/i);
  expect(dispute).not.toHaveBeenCalled();
  await userEvent.type(screen.getByLabelText(/what is not fixed/i), "Still broken");
  await userEvent.click(screen.getByRole("button", { name: "Disapprove the work" }));
  expect(dispute).toHaveBeenCalledWith("NS-000002", { case_token: "code-123", reason: "Still broken" });
});

test("the citizen sees what was done, with photos, before answering", async () => {
  const get = vi.spyOn(client.api, "resolution").mockResolvedValue({
    grievance_id: "NS-000002", status: "PROVISIONALLY_CLOSED", latest_state: null, label: "", complaint: { description: "Pothole", submitted_at: "2026-12-01T10:00:00Z", photos: ["/c1"] },
    cycles: [{ id: 1, number: 1, state: "", result: null, opened_at: "", asked_at: null, reminders_sent: 0, last_reminder_at: null, unresponsive_at: null, escalated_at: null, ended_at: null,
      policy_version: 1, report: { id: 1, officer_id: null, action_text: "Filled with asphalt", created_at: "2026-12-05T10:00:00Z" }, report_check: null, citizen_answer: null, field_verifications: [], events: [],
      evidence: [{ id: 1, stage: "before", media_type: "image/jpeg", sha256: null, uploaded_at: "", url: "/b1" }, { id: 2, stage: "after", media_type: "image/jpeg", sha256: null, uploaded_at: "", url: "/a1" }] }],
  });
  await open(false);
  await userEvent.type(await screen.findByLabelText(/phone/i), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Show what was done" }));
  expect(await screen.findByText("Filled with asphalt")).toBeInTheDocument();
  expect(screen.getByText(/5 December 2026/)).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Before the work" })).toHaveAttribute("src", `${client.BASE}/b1`);
  expect(screen.getByRole("img", { name: "After the work" })).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Your photo" })).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith("NS-000002", { phone: "9876543210" });
});

test("other citizens still use their phone number", async () => {
  const confirm = vi.spyOn(client.api, "confirmResolution").mockResolvedValue({ grievance_id: "NS-000002", status: "CLOSED" });
  await open(false);
  await userEvent.type(await screen.findByLabelText(/phone/i), "9876543210");
  expect(screen.queryByLabelText(/case code/i)).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Approve the work" })).toBeNull();  // first who it is, then the decision
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  await userEvent.click(await screen.findByRole("button", { name: "Approve the work" }));
  expect(confirm).toHaveBeenCalledWith("NS-000002", { phone: "9876543210" });
});

test.each([
  ["मराठी", "पहा", "मला कोड पाठवा", "विभागाकडे पाठवली", "mr"],
  ["हिंदी", "देखें", "मुझे कोड भेजें", "विभाग को भेजी गई", "hi"],
])("the page works in %s", async (label, trackBtn, confirmBtn, assigned, code) => {
  vi.spyOn(client.api, "grievance").mockResolvedValue({
    ...detail(false), history: [{ from: "SUBMITTED", to: "ASSIGNED", actor: "HUMAN", at: "2026-12-01T10:00:00Z", note: "assigned to D001" }],
  });
  vi.spyOn(client.api, "confirmCode").mockRejectedValue(new client.ApiError(403, "phone number or case code does not match this grievance"));
  render(<><LangPicker /><Track /></>);
  await userEvent.click(screen.getByRole("button", { name: label }));
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: trackBtn }));
  expect(await screen.findByText(assigned)).toBeInTheDocument();
  expect(screen.getByRole("main")).toHaveAttribute("lang", code);
  await userEvent.click(screen.getByRole("button", { name: confirmBtn }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  const page = document.body.textContent!.replace(/NS-000002|English/g, "");
  expect(page).not.toMatch(/[A-Za-z]{3,}/);
});

test("the chosen language is kept when the citizen comes back to the page", async () => {
  const { unmount } = render(<><LangPicker /><Track /></>);
  await userEvent.click(screen.getByRole("button", { name: "मराठी" }));
  unmount();
  render(<Track />);
  expect(screen.getByRole("heading", { name: "तक्रारीची स्थिती" })).toBeInTheDocument();
});

test("the citizen sees the car at the current stage, and nothing about AI or recommendations", async () => {
  const why = vi.spyOn(client.api, "why");
  vi.spyOn(client.api, "grievance").mockResolvedValue({
    ...detail(false), status: "HUMAN_REVIEW", history: [
      { from: null, to: "SUBMITTED", actor: "CITIZEN", at: "2026-12-01T10:00:00Z", note: "citizen confirmed draft" },
      { from: "SUBMITTED", to: "HUMAN_REVIEW", actor: "AI_SYSTEM", at: "2026-12-01T10:00:00Z", note: "AI confidence 0.61 below 0.7" },
    ],
  });
  const { container } = render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  expect(await screen.findByText("Human Review")).toBeInTheDocument();
  expect(container.querySelector(".road-car")).toHaveStyle({ "--stage": "0" });
  expect(container.textContent).not.toMatch(/\bAI\b|recommend|routing|confidence/i);
  expect(why).not.toHaveBeenCalled();
});

test("a logged-in citizen sends a reminder and needs no phone number", async () => {
  client.citizen.set({ token: "t", expires_at: Date.now() / 1000 + 60, phone: "9876543210" });
  const remind = vi.spyOn(client.api, "remind").mockResolvedValue({ sent: true });
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail(false), status: "ASSIGNED" });
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  await userEvent.click(await screen.findByRole("button", { name: "Send a reminder" }));
  expect(remind).toHaveBeenCalledWith("NS-000002", {});
  expect(await screen.findByRole("status")).toHaveTextContent("Reminder sent");
  remind.mockRejectedValue(new client.ApiError(429, "soon"));
  await userEvent.click(screen.getByRole("button", { name: "Send a reminder" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("24 hours");
  client.citizen.clear();
});

test("a confidential case asks for its code, and says when the code is wrong", async () => {
  const ask = vi.spyOn(client.api, "confirmCode").mockRejectedValue(new client.ApiError(403, "no"));
  await open(true);
  await userEvent.click(await screen.findByRole("button", { name: "Send me the code" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Enter the private case code");
  expect(ask).not.toHaveBeenCalled();
  await userEvent.type(screen.getByLabelText(/case code/i), "nope");
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("code is not right");
});

test("a case the AI could not sort is also answered with its code", async () => {
  const confirm = vi.spyOn(client.api, "confirmResolution").mockResolvedValue({ grievance_id: "NS-000002", status: "CLOSED" });
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail(false), needs_code: true });
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  await userEvent.type(await screen.findByLabelText(/case code/i), "code-9");
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  await userEvent.click(await screen.findByRole("button", { name: "Approve the work" }));
  expect(confirm).toHaveBeenCalledWith("NS-000002", { case_token: "code-9" });
});

test("only a citizen verified by a phone code can approve or disapprove", async () => {
  client.citizen.set({ token: "t", expires_at: Date.now() / 1000 + 60, phone: "9876543210" });
  const mine = { phone: "9876543210", case_token: "private-1" };
  const send = vi.spyOn(client.api, "confirmCode").mockResolvedValue({ needed: true });
  const verify = vi.spyOn(client.api, "confirmVerify").mockRejectedValueOnce(new client.ApiError(401, "wrong code")).mockResolvedValue({ verified: "pass" });
  const confirm = vi.spyOn(client.api, "confirmResolution").mockRejectedValueOnce(new client.ApiError(428, "again")).mockResolvedValue({ grievance_id: "NS-000002", status: "CLOSED" });
  await open(true);
  await userEvent.type(await screen.findByLabelText(/case code/i), "private-1");
  expect(screen.queryByRole("button", { name: /approve the work/i })).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  expect(send).toHaveBeenCalledWith("NS-000002", mine);
  await userEvent.type(await screen.findByLabelText("Code sent to your phone"), "000000");
  await userEvent.click(screen.getByRole("button", { name: "Verify" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("That code is not right");
  expect(screen.queryByRole("button", { name: /approve the work/i })).toBeNull();
  await userEvent.clear(screen.getByLabelText("Code sent to your phone"));
  await userEvent.type(screen.getByLabelText("Code sent to your phone"), "482913");
  await userEvent.click(screen.getByRole("button", { name: "Verify" }));
  expect(verify).toHaveBeenLastCalledWith("NS-000002", { ...mine, otp: "482913" });
  expect(await screen.findByText(/You are verified/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Disapprove the work" })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Approve the work" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("Verify your phone again");  // the pass ran out
  await userEvent.click(screen.getByRole("button", { name: "Send me the code" }));
  await userEvent.type(await screen.findByLabelText("Code sent to your phone"), "482913");
  await userEvent.click(screen.getByRole("button", { name: "Verify" }));
  await userEvent.click(await screen.findByRole("button", { name: "Approve the work" }));
  expect(await screen.findByText(/Confirmed: Closed/)).toBeInTheDocument();
  expect(confirm).toHaveBeenLastCalledWith("NS-000002", { case_token: "private-1", verified: "pass" });
  client.citizen.clear();
});

const again = {
  status: "REOPENED", submitted_at: "2026-01-01T09:30:00Z", due_at: "2026-01-06T09:30:00Z",
  deadlines: {
    original: { from: "2026-01-01T09:30:00Z", due_at: "2026-01-06T09:30:00Z", status: "missed" as const },
    rework: [{ round: 1, from: "2026-01-06T19:00:00Z", due_at: "2026-01-09T19:00:00Z", days: 3, status: "running" as const }],
  },
};

test("a reopened case shows its original deadline and, apart from it, the one for the rework", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail(false), ...again });
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  const box = await screen.findByRole("region", { name: "Deadlines" });
  const [original, rework] = Array.from(box.querySelectorAll("li"));
  expect(original).toHaveTextContent(/Original deadline: 6 January 2026.*Submitted: 1 January 2026.*Missed/);
  // 00:30 in India on the 7th and the 10th, still the evening before in UTC
  expect(rework).toHaveTextContent(/Rework deadline: 10 January 2026.*Reopened: 7 January 2026.*Running/);
});

test("a case that was never reopened shows one deadline, as before", async () => {
  await open(false);
  expect(await screen.findByText(/due 2 December 2026/)).toBeInTheDocument();
  expect(screen.queryByRole("region", { name: "Deadlines" })).not.toBeInTheDocument();
});

test("a citizen sees what a change of the rules did to the complaint", async () => {
  const name = (en: string, mr: string) => ({ en, hi: en, mr });
  const landmark = { id: "landmark", type: "text" as const, low: null, high: null, prompt: name("Nearest public landmark", "जवळची खूण"), options: [] };
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail(false), status: "ASSIGNED", questions: [landmark], policy_changes: [
    { version: 2, at: "2026-01-02T10:00:00Z", department: [name("Public Works Department", "सार्वजनिक बांधकाम"), name("Road Inspection Cell", "रस्ते तपासणी")], due_at: ["2026-01-06T09:30:00Z", "2026-01-05T09:30:00Z"], asks: [landmark] }] });
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  const card = await screen.findByRole("region", { name: "The rules for this complaint changed" });
  expect(card).toHaveTextContent(/Public Works Department.*Road Inspection Cell/);
  expect(card).toHaveTextContent(/6 Jan.*5 Jan/);
  expect(card).toHaveTextContent("Nearest public landmark");
  expect(card).toHaveTextContent(/number, history and submission date stay the same/);
});

test("a citizen sees every department's part, and nothing about officers or scores", async () => {
  const name = (en: string, mr: string) => ({ en, hi: en, mr });
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail(false), status: "IN_PROGRESS", departments: [
    { number: 1, department_name: name("Water Supply", "पाणी"), status: "COMPLETED", primary: true, mandatory: true, completed_at: "2026-12-03T10:00:00Z", after: [], waiting_for: [] },
    { number: 2, department_name: name("Public Works", "बांधकाम"), status: "BLOCKED", primary: false, mandatory: true, completed_at: null, after: [1, 3], waiting_for: [name("Electricity", "वीज")] },
    { number: 3, department_name: name("Electricity", "वीज"), status: "ESCALATED", primary: false, mandatory: true, completed_at: null, after: [], waiting_for: [] }] });
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  const part = await screen.findByRole("region", { name: "Departments at work" });
  expect(part).toHaveTextContent("1/3 departments finished");
  expect(part).toHaveTextContent("Waiting for: Electricity");
  expect(part).toHaveTextContent("The supervisor is deciding");
  expect(part).not.toHaveTextContent(/[Rr]ecommend|D0\d\d|%/);
  expect(screen.queryAllByTestId(/^planet-/)).toHaveLength(0);  // the solar system is for the supervisor only
});

test("without a login a reminder is sent with the phone number, as in the app", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail(false), status: "ASSIGNED" });
  const remind = vi.spyOn(client.api, "remind").mockResolvedValue({ sent: true });
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  await userEvent.type(await screen.findByLabelText(/phone/i), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Send a reminder" }));
  expect(remind).toHaveBeenCalledWith("NS-000002", { phone: "9876543210" });
});

test("the citizen sees how far up the complaint is and by when to expect an answer, without any figures", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail(false), status: "REOPENED", stage: { level: "supervisor", reopened: 1, escalated: 1, expected_by: "2027-01-09T10:00:00Z",
    times: [{ at: "2026-12-05T10:00:00Z", what: "reopened" }, { at: "2026-12-05T10:00:00Z", what: "supervisor" }] } });
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  const box = await screen.findByRole("region", { name: "Stage of your complaint" });
  expect(box).toHaveTextContent(/supervisor is watching your complaint now.*Answer expected by: 9 January 2027/);
  expect(box.querySelectorAll("li")).toHaveLength(2);
});
