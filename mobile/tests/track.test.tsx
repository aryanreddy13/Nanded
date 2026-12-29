import { fireEvent, screen } from "@testing-library/react-native";
import Track from "../src/app/track";
import { ApiError, api, type Grievance } from "../src/lib/api";
import { show } from "./helpers";

afterEach(() => jest.restoreAllMocks());

const found = (more: Partial<Grievance> = {}): Grievance => ({
  grievance_id: "NS-000002", status: "PROVISIONALLY_CLOSED", sensitive: false, due_at: "2026-12-27T10:00:00Z", history: [
    { to: "SUBMITTED", actor: "CITIZEN", at: "", note: "citizen confirmed draft" },
    { to: "HUMAN_REVIEW", actor: "AI_SYSTEM", at: "", note: "AI confidence 0.61 below 0.7" },
  ], ...more,
});

async function search(lang = "en", button = "Track") {
  await show(<Track />, lang);
  await fireEvent.changeText(await screen.findByPlaceholderText("NS-000001"), " ns-000002 ");
  await fireEvent.press(await screen.findByRole("button", { name: button }));
}

test("shows the case and the car, and nothing about AI", async () => {
  const get = jest.spyOn(api, "grievance").mockResolvedValue(found());
  await search();
  expect(await screen.findByText(/27 December 2026/)).toBeOnTheScreen();
  expect(get).toHaveBeenCalledWith("NS-000002");
  expect(screen.getByTestId("car")).toBeOnTheScreen();
  expect(screen.getByText("Human Review")).toBeOnTheScreen();
  expect(screen.queryByText(/\bAI\b|recommend|confidence/i)).toBeNull();
});

test("a citizen confirms with their phone number", async () => {
  jest.spyOn(api, "grievance").mockResolvedValueOnce(found()).mockResolvedValue(found({ status: "CLOSED" }));
  jest.spyOn(api, "confirmCode").mockResolvedValue({ needed: true });
  const ok = jest.spyOn(api, "confirmFixed").mockResolvedValue({ status: "CLOSED" });
  await search();
  await screen.findByText("Is the problem fixed?");
  expect(screen.queryByLabelText("Phone number you gave")).toBeNull(); // the login has it
  await fireEvent.press(screen.getByRole("button", { name: "Confirm resolved" }));
  await fireEvent.changeText(await screen.findByLabelText("Code sent to your phone"), "482913");
  await fireEvent.press(screen.getByRole("button", { name: "Close the case" }));
  expect(await screen.findByText("Confirmed: Closed")).toBeOnTheScreen();
  expect(ok).toHaveBeenCalledWith("NS-000002", { phone: "9876543210", otp: "482913" });
});

test("a private case is reopened with its code", async () => {
  jest.spyOn(api, "grievance").mockResolvedValue(found({ sensitive: true }));
  const no = jest.spyOn(api, "notFixed").mockResolvedValue({ status: "REOPENED" });
  await search();
  await fireEvent.changeText(await screen.findByLabelText("Private case code"), "code-1");
  await fireEvent.press(screen.getByRole("button", { name: "Dispute / Reopen" }));
  expect(await screen.findByText("Disputed: Reopened")).toBeOnTheScreen();
  expect(no).toHaveBeenCalledWith("NS-000002", { case_token: "code-1", reason: "Issue not resolved" });
});

test("works in Marathi, and says when a number is unknown", async () => {
  jest.spyOn(api, "grievance").mockRejectedValueOnce(new ApiError(404, "x")).mockResolvedValue(found());
  await search("mr", "पहा");
  expect(await screen.findByRole("alert")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "पहा" }));
  expect(await screen.findByText(/27 डिसेंबर 2026/)).toBeOnTheScreen();
  expect(screen.queryByText(/citizen confirmed/)).toBeNull();
});

test("a private case asks for its code before anything is sent", async () => {
  jest.spyOn(api, "grievance").mockResolvedValue(found({ sensitive: true }));
  const send = jest.spyOn(api, "confirmCode").mockRejectedValue(new ApiError(403, "no"));
  await search();
  await fireEvent.press(await screen.findByRole("button", { name: "Confirm resolved" }));
  expect(await screen.findByText(/Enter the private case code/)).toBeOnTheScreen();
  expect(send).not.toHaveBeenCalled();
  await fireEvent.changeText(screen.getByLabelText("Private case code"), "nope");
  await fireEvent.press(screen.getByRole("button", { name: "Confirm resolved" }));
  expect(await screen.findByText(/private case code is not right/)).toBeOnTheScreen();
  expect(send).toHaveBeenCalledWith("NS-000002", { case_token: "nope", phone: "9876543210" });
});

test("a citizen sends a reminder, once a day", async () => {
  jest.spyOn(api, "grievance").mockResolvedValue(found({ status: "ASSIGNED" }));
  const remind = jest.spyOn(api, "remind").mockResolvedValueOnce({ sent: true }).mockRejectedValue(new ApiError(429, "soon"));
  await search();
  await fireEvent.press(await screen.findByRole("button", { name: "Send a reminder" }));
  expect(await screen.findByText(/^Reminder sent/)).toBeOnTheScreen();
  expect(remind).toHaveBeenCalledWith("NS-000002", {});
  await fireEvent.press(screen.getByRole("button", { name: "Send a reminder" }));
  expect(await screen.findByText(/last 24 hours/)).toBeOnTheScreen();
});

test("a reopened case shows its original deadline and the one for the rework", async () => {
  jest.spyOn(api, "grievance").mockResolvedValue(found({ status: "REOPENED", submitted_at: "2026-01-01T09:30:00Z", due_at: "2026-01-06T09:30:00Z",
    deadlines: {
    original: { from: "2026-01-01T09:30:00Z", due_at: "2026-01-06T09:30:00Z", status: "missed" as const },
    rework: [{ round: 1, from: "2026-01-06T19:00:00Z", due_at: "2026-01-09T19:00:00Z", days: 3, status: "running" as const }],
  } }));
  await search();
  expect(await screen.findByText("Original deadline: 6 January 2026")).toBeOnTheScreen();
  expect(screen.getByText("Rework deadline: 10 January 2026")).toBeOnTheScreen(); // 00:30 in India, still the 9th in UTC
  expect(screen.getByText("Missed")).toBeOnTheScreen();
  expect(screen.getByText("Running")).toBeOnTheScreen();
});
