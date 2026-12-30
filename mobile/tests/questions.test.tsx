import { fireEvent, screen } from "@testing-library/react-native";
import Register from "../src/app/register";
import Track from "../src/app/track";
import { ApiError, api, type Question } from "../src/lib/api";
import { draft, show } from "./helpers";

const all = (en: string) => ({ en, hi: en, mr: en });
const landmark: Question = { id: "landmark", type: "text", low: null, high: null, prompt: all("Nearest public landmark"), options: [] };
const blocked: Question = { id: "access_blocked", type: "boolean", low: null, high: null, prompt: all("Is access blocked?"), options: [] };

afterEach(() => jest.restoreAllMocks());

test("tracking asks only for what a new policy needs", async () => {
  const base = { grievance_id: "NND-2026-000123", status: "ASSIGNED", sensitive: false, submitted_at: "2026-01-01T09:30:00Z", due_at: "2026-01-05T09:30:00Z", history: [], department_name: all("Road Inspection Cell") };
  jest.spyOn(api, "grievance").mockResolvedValueOnce({ ...base, questions: [landmark] }).mockResolvedValue({ ...base, questions: [] });
  const answer = jest.spyOn(api, "answer").mockResolvedValue({ questions: [] });
  await show(<Track />);
  await fireEvent.changeText(await screen.findByPlaceholderText("NS-000001"), "NND-2026-000123");
  await fireEvent.press(await screen.findByRole("button", { name: "Track" }));
  expect(await screen.findByText(/Road Inspection Cell/)).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText("Nearest public landmark"), "Bus stand");
  await fireEvent.press(screen.getByRole("button", { name: "Save answers" }));
  expect(answer).toHaveBeenCalledWith("NND-2026-000123", { answers: { landmark: "Bus stand" } });
  expect(await screen.findByText(/your answers were added/)).toBeOnTheScreen();
  expect(screen.queryByLabelText("Nearest public landmark")).toBeNull();
});

test("rules that change before sending are asked about, and the complaint is kept", async () => {
  jest.spyOn(api, "draft").mockResolvedValue(draft({ ready_to_confirm: true, reply_text: "Is this right?" }));
  jest.spyOn(api, "submit").mockRejectedValueOnce(new ApiError(409, { code: "questions", message: "one more detail is needed" })).mockResolvedValue({ grievance_id: "NS-000009", status: "ASSIGNED" });
  const answers = jest.spyOn(api, "draftAnswers")
    .mockResolvedValueOnce(draft({ questions: [blocked], missing_details: ["access_blocked"], reply_text: "Is access blocked?" }))
    .mockResolvedValue(draft({ questions: [], ready_to_confirm: true, reply_text: "Ready to send." }));
  await show(<Register />);
  await fireEvent.changeText(await screen.findByPlaceholderText(/./), "Big pothole");
  await fireEvent.press(screen.getByRole("button", { name: "Send" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Confirm and submit" }));
  await fireEvent.press(await screen.findByRole("radio", { name: "No" }));
  await fireEvent.press(screen.getByRole("button", { name: "Save answers" }));
  expect(answers).toHaveBeenLastCalledWith(expect.objectContaining({ draft_id: "d1", answers: { access_blocked: false } }));
  await fireEvent.press(await screen.findByRole("button", { name: "Confirm and submit" }));
  expect(await screen.findByText("NS-000009")).toBeOnTheScreen();
});

test("the citizen sees who has the complaint and answers the department's question", async () => {
  const base = { grievance_id: "NS-000002", status: "ASSIGNED", sensitive: false, due_at: "2026-12-05T09:30:00Z", history: [], department_name: all("Public Works"), handover: { waiting: true, accepted_at: null, supervisor_decides: false } };
  jest.spyOn(api, "grievance").mockResolvedValueOnce({ ...base, asked_by_department: [{ id: 4, question: "Which bridge is it?", answered: false }] }).mockResolvedValue({ ...base, asked_by_department: [] });
  const answer = jest.spyOn(api, "answerDepartment").mockResolvedValue({ answered: true });
  await show(<Track />);
  await fireEvent.changeText(await screen.findByPlaceholderText("NS-000001"), "NS-000002");
  await fireEvent.press(await screen.findByRole("button", { name: "Track" }));
  expect(await screen.findByText(/Sent to Public Works/)).toBeOnTheScreen();
  await fireEvent.changeText(screen.getByLabelText("Your answer"), "The one near the school");
  await fireEvent.press(screen.getByRole("button", { name: "Send the answer" }));
  expect(answer).toHaveBeenCalledWith("NS-000002", 4, { answer: "The one near the school" });
  expect(await screen.findByText(/your answer was sent/)).toBeOnTheScreen();
});
