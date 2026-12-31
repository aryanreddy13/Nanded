import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import * as ImagePicker from "expo-image-picker";
import Register from "../src/app/register";
import { ApiError, api } from "../src/lib/api";
import { play, useVoice } from "../src/lib/audio";
import { whereAmI } from "../src/lib/where";
import type { SameMatch } from "../../frontend/src/api/types";
import { draft, show } from "./helpers";

jest.mock("expo-image-picker", () => ({ requestCameraPermissionsAsync: jest.fn(), launchCameraAsync: jest.fn(), launchImageLibraryAsync: jest.fn() }));

beforeEach(() => { jest.spyOn(api, "health").mockResolvedValue({ photo_check: true }); jest.spyOn(api, "same").mockResolvedValue({ match: null, emergency_banner: null }); });
afterEach(() => { jest.restoreAllMocks(); jest.mocked(whereAmI).mockImplementation(async () => null); });

async function say(text: string) {
  await fireEvent.changeText(await screen.findByPlaceholderText("Describe your problem…"), text);
  await fireEvent.press(screen.getByRole("button", { name: "Send" }));
}

test("a complaint goes from words to a yes, a taluka and a number", async () => {
  const guess = { category_id: "C001", label: "Potholes" };
  const send = jest.spyOn(api, "draft")
    .mockResolvedValueOnce(draft({ reply_text: "Is this about Potholes?", category_guess: guess, missing_details: ["category"], reply_audio_url: "/api/tts?text_id=1" }))
    .mockResolvedValueOnce(draft({ taluka_options: [{ id: "Andheri", label: "Andheri", group: "Mumbai" }, { id: "Loha", label: "Loha", group: "Nanded" }], missing_details: ["taluka"] }))
    .mockResolvedValueOnce(draft({ reply_text: "All done?", ready_to_confirm: true, location: { taluka: "Andheri", locality: null } }));
  const submit = jest.spyOn(api, "submit").mockResolvedValue({ grievance_id: "NS-000009", status: "ASSIGNED" });
  await show(<Register />);
  await say("big pothole");
  expect(screen.getByRole("button", { name: "Ask Sevak" })).toBeOnTheScreen(); // stays during the conversation
  expect(await screen.findByText("Is this about Potholes?")).toBeOnTheScreen();
  expect(play).toHaveBeenCalledWith({ url: "/api/tts?text_id=1" });
  expect(screen.queryByText(/urgen/i)).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Yes, that is right" }));
  expect(send).toHaveBeenLastCalledWith({ session_id: "session-1", language: "en", draft_id: "d1", text: "C001" });
  await fireEvent.press(await screen.findByRole("button", { name: "Which taluka is it in?" }));
  await fireEvent.changeText(screen.getByLabelText("Search taluka…"), "mumbai");
  expect(screen.queryByText("Loha")).toBeNull();
  await fireEvent.press(screen.getByText("Andheri"));
  expect(await screen.findByText("All done?")).toBeOnTheScreen();
  expect(screen.queryByText("C001")).toBeNull();
  expect(screen.queryByLabelText("Phone (optional)")).toBeNull();
  await fireEvent(screen.getByRole("switch", { name: "Keep my details anonymous" }), "valueChange", true);
  await fireEvent.press(screen.getByRole("button", { name: "Confirm and submit" }));
  expect(await screen.findByText("NS-000009")).toBeOnTheScreen();
  expect(submit).toHaveBeenCalledWith({ draft_id: "d1", confirm: true, phone: "9876543210", idempotency_key: "session-1", anonymous: true });
});

test("a photo from the camera captures live GPS + accuracy, and suggests categories", async () => {
  jest.mocked(whereAmI).mockResolvedValue({ lat: 18.96, lon: 77.13, accuracy_m: 15 });
  jest.mocked(ImagePicker.requestCameraPermissionsAsync).mockResolvedValue({ granted: true } as never);
  jest.mocked(ImagePicker.launchCameraAsync).mockResolvedValue({ canceled: false, assets: [{ uri: "file:///p.jpg" }] } as never);
  const photo = jest.spyOn(api, "photo").mockResolvedValue({ status: "suggest", message: "It looks like this:", suggestions: [{ category_id: "C001", label: "Potholes", confidence: 0.97 }] });
  const send = jest.spyOn(api, "draft").mockResolvedValue(draft());
  await show(<Register />);
  await fireEvent.press(await screen.findByRole("button", { name: "Take a photo" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Potholes · 97%" }));
  expect(photo).toHaveBeenCalledWith(expect.objectContaining({
    session_id: "session-1", language: "en", draft_id: undefined, photo: "file:///p.jpg",
    lat: 18.96, lon: 77.13, accuracy_m: 15, captured_at: expect.any(String),
  }));
  expect(screen.getByText(/±15 m/)).toBeOnTheScreen();
  expect(send).toHaveBeenCalledWith(expect.objectContaining({ text: "C001" }));
});

test("a refused camera says what to do and still allows submitting without photo", async () => {
  jest.mocked(ImagePicker.requestCameraPermissionsAsync).mockResolvedValue({ granted: false } as never);
  await show(<Register />);
  await fireEvent.press(await screen.findByRole("button", { name: "Take a photo" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/phone's settings/);
  expect(screen.getByText(/submit without a photo/i)).toBeOnTheScreen();
});

test("a recording is sent and its words are shown", async () => {
  jest.mocked(useVoice).mockReturnValue({ recording: true, toggle: async () => "file:///v.m4a" });
  const send = jest.spyOn(api, "draftAudio").mockResolvedValue(draft({ transcript: "no water for days" }));
  await show(<Register />);
  await fireEvent.press(await screen.findByRole("button", { name: "Stop" }));
  expect(await screen.findByText("no water for days")).toBeOnTheScreen();
  expect(send).toHaveBeenCalledWith(expect.objectContaining({ audio: "file:///v.m4a" }));
  jest.mocked(useVoice).mockReturnValue({ recording: false, toggle: async () => null });
});

test("a private case shows its code once registered", async () => {
  jest.spyOn(api, "draft").mockResolvedValue(draft({ shield: true, ready_to_confirm: true }));
  jest.spyOn(api, "submit").mockResolvedValue({ grievance_id: "NS-000010", status: "HUMAN_REVIEW", case_token: "secret-code" });
  await show(<Register />);
  await say("harassment");
  expect(await screen.findByText(/^Confidential/)).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Confirm and submit" }));
  expect(await screen.findByText("secret-code")).toBeOnTheScreen();
});

test("no connection and a server refusal are both explained", async () => {
  const send = jest.spyOn(api, "draft").mockRejectedValueOnce(new TypeError("Network request failed"));
  await show(<Register />);
  await say("hello");
  expect(await screen.findByText("Could not reach the server. Try again.")).toBeOnTheScreen();
  send.mockRejectedValueOnce(new ApiError(422, { message: "Too short" }));
  await say("hi");
  await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Too short"));
});

test("a gallery picture is sent without a place or time", async () => {
  jest.mocked(ImagePicker.launchImageLibraryAsync).mockResolvedValue({ canceled: false, assets: [{ uri: "file:///old.jpg" }] } as never);
  const photo = jest.spyOn(api, "photo").mockResolvedValue({ status: "matches", message: "It matches.", suggestions: [] });
  await show(<Register />);
  await fireEvent.press(await screen.findByRole("button", { name: "Choose a photo" }));
  expect(await screen.findByText("It matches.")).toBeOnTheScreen();
  expect(photo).toHaveBeenCalledWith({ session_id: "session-1", language: "en", draft_id: undefined, photo: "file:///old.jpg" });
});

const match = (more: Partial<SameMatch> = {}): SameMatch => ({
  kind: "area", sure: true, grievance_id: "NS-000001", people: 12, people_text: "", problem: "Potholes", place: "Loha", department: "Public Works", status: "ASSIGNED", status_text: "", due_at: "", area_title: null,
  choices: ["same", "help", "different"], text: "Public Works is working on it, due 4 January.", ...more,
});
async function confirmWith(found: SameMatch, d = draft({ ready_to_confirm: true })) {
  jest.mocked(api.same).mockResolvedValue({ match: found, emergency_banner: null });
  jest.spyOn(api, "draft").mockResolvedValue(d);
  await show(<Register />);
  await say("big pothole");
  await fireEvent.press(await screen.findByRole("button", { name: "Confirm and submit" }));
}

test("joining the case of others is one tap and makes no new complaint", async () => {
  const submit = jest.spyOn(api, "submit"), join = jest.spyOn(api, "join").mockResolvedValue({ ...match(), people: 13, joined: true, first: false });
  await confirmWith(match());
  expect(await screen.findByText("12 people reported this")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Same problem, join" }));
  expect(await screen.findByText("NS-000001")).toBeOnTheScreen();
  expect(screen.getByText("13 people reported this")).toBeOnTheScreen();
  expect(join).toHaveBeenCalledWith("NS-000001", { phone: "9876543210", session_id: "session-1", language: "en", draft_id: "d1" });
  expect(submit).not.toHaveBeenCalled();
});

test("personal help gives a case of one's own and the numbers to call", async () => {
  jest.spyOn(api, "helpMe").mockResolvedValue({ grievance_id: "NS-000009", main_case_id: "NS-000001", status: "SUBMITTED", new: true, banner: "" });
  await confirmWith(match());
  await fireEvent.press(await screen.findByRole("button", { name: "I need help myself" }));
  expect(await screen.findByText("NS-000009")).toBeOnTheScreen();
  expect(screen.getByRole("button", { name: /112/ })).toBeOnTheScreen();
});

test("the own case: urgent asks why; a different problem is sent as new", async () => {
  const add = jest.spyOn(api, "addUpdate").mockRejectedValue(new Error("offline"));
  const submit = jest.spyOn(api, "submit").mockResolvedValue({ grievance_id: "NS-000010", status: "SUBMITTED", people: 1 });
  await confirmWith(match({ kind: "mine", people: 1, choices: ["details", "urgent", "different"] }));
  await fireEvent.press(await screen.findByRole("button", { name: "It has become urgent" }));
  await fireEvent.press(screen.getByRole("button", { name: "It got worse" }));
  expect(add).toHaveBeenCalledWith("NS-000001", expect.objectContaining({ kind: "urgent", reason: "worse", text: "Big pothole" }));
  expect(await screen.findByText("You already reported this")).toBeOnTheScreen(); // offline: the choices stay
  await fireEvent.press(screen.getByRole("button", { name: "This is a different problem" }));
  expect(await screen.findByText("1 person reported this")).toBeOnTheScreen();
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ different: true }));
});

test("an emergency is sent without looking for other cases", async () => {
  jest.spyOn(api, "submit").mockResolvedValue({ grievance_id: "NS-000011", status: "SUBMITTED" });
  await confirmWith(match(), draft({ ready_to_confirm: true, emergency: true }));
  expect(await screen.findByText("NS-000011")).toBeOnTheScreen();
  expect(api.same).not.toHaveBeenCalled();
});
