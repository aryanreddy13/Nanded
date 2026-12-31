import { fireEvent, screen, waitFor } from "@testing-library/react-native";
import { Linking } from "react-native";
import Register from "../src/app/register";
import { api } from "../src/lib/api";
import { whereAmI } from "../src/lib/where";
import { draft, show } from "./helpers";

const HERE = { lat: 19.1, lon: 77.3, accuracy_m: 20 };
beforeEach(() => { jest.spyOn(api, "health").mockResolvedValue({ photo_check: false }); });
afterEach(() => { jest.restoreAllMocks(); jest.mocked(whereAmI).mockImplementation(async () => null); });

async function say(text: string) {
  await fireEvent.changeText(await screen.findByPlaceholderText("Describe your problem…"), text);
  await fireEvent.press(screen.getByRole("button", { name: "Send" }));
}

test("a heart attack offers the calls and sends the location, and asks no question", async () => {
  jest.mocked(whereAmI).mockImplementation(async () => HERE);
  const open = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);
  jest.spyOn(api, "draft").mockResolvedValue(draft({ emergency: true, reply_text: "Help has been alerted.", help: { state: "sent", sent_to: ["ambulance", "police"], has_location: false } }));
  const alert = jest.spyOn(api, "emergency").mockResolvedValue({ state: "sent", sent_to: ["ambulance", "police"], has_location: true });
  await show(<Register />);
  await say("heart attack");
  await fireEvent.press(await screen.findByRole("button", { name: "Call 108 for an ambulance" }));
  expect(open).toHaveBeenCalledWith("tel:108");
  expect(await screen.findByText("Your location was sent.")).toBeOnTheScreen();
  expect(screen.getByText("Alert sent to: ambulance, police")).toBeOnTheScreen();
  expect(alert).toHaveBeenCalledTimes(1);
  expect(alert).toHaveBeenCalledWith(expect.objectContaining({ draft_id: "d1", ...HERE }));
  expect(screen.queryByRole("button", { name: "Confirm and submit" })).toBeNull();
});

test("a failed alert is never shown as sent", async () => {
  const failed = { state: "failed" as const, sent_to: [], has_location: false };
  jest.spyOn(api, "draft").mockResolvedValue(draft({ emergency: true, help: failed }));
  jest.spyOn(api, "emergency").mockResolvedValue(failed);
  await show(<Register />);
  await say("heart attack");
  expect(await screen.findByText("Alert NOT sent. Call 112 or 108.")).toBeOnTheScreen();
  expect(screen.queryByText(/Alert sent to/)).toBeNull();
});

test("the phone's location answers where it is", async () => {
  jest.mocked(whereAmI).mockImplementation(async () => HERE);
  const send = jest.spyOn(api, "draft")
    .mockResolvedValueOnce(draft({ missing_details: ["taluka"], reply_text: "Which taluka?" }))
    .mockResolvedValue(draft({ ready_to_confirm: true, reply_text: "Is this right?", location: { taluka: "Loha", locality: null }, place_text: "Loha", place_from_device: true }));
  await show(<Register />);
  await say("pothole");
  expect(await screen.findByText("Is this right?")).toBeOnTheScreen();
  expect(send).toHaveBeenLastCalledWith({ session_id: "session-1", language: "en", draft_id: "d1", text: "", ...HERE });
  expect(screen.getByText("From your phone's location")).toBeOnTheScreen();
});

test("changing the language changes every line on the screen", async () => {
  jest.spyOn(api, "draft").mockResolvedValue(draft({ description: "pothole", reply_text: "Is this right?", reply_ref: "reply:0", ready_to_confirm: true }));
  const change = jest.spyOn(api, "language").mockResolvedValue({
    draft: draft({ language: "hi", description: "pothole", ready_to_confirm: true }), labels: {}, words: { pothole: "गड्ढा" }, replies: { "reply:0": { text: "क्या यह सही है?", audio_url: "/a" } } });
  await show(<Register />);
  await say("pothole");
  await screen.findByText("Is this right?");
  await fireEvent.press(screen.getByRole("button", { name: "हिंदी" }));
  expect(await screen.findByText("क्या यह सही है?")).toBeOnTheScreen();
  expect(screen.queryByText("Is this right?")).toBeNull();
  expect(screen.queryByText("pothole")).toBeNull();
  await waitFor(() => expect(change).toHaveBeenCalledTimes(1));
  expect(change).toHaveBeenCalledWith(expect.objectContaining({ language: "hi", refs: ["reply:0"] }));
});

test("the citizen is never asked to send the alert; only one that failed can be tried again", async () => {
  const failed = { state: "failed" as const, sent_to: [], has_location: false };
  const alert = jest.spyOn(api, "emergency").mockResolvedValue(failed);
  const spy = jest.spyOn(api, "draft").mockResolvedValue(draft({ emergency: true }));
  await show(<Register />);
  await say("accidents happen here");
  await screen.findByRole("button", { name: "Call 108 for an ambulance" });
  expect(screen.queryByRole("button", { name: /alert/i })).toBeNull();
  spy.mockResolvedValue(draft({ emergency: true, help: failed }));
  await say("heart attack");
  expect(await screen.findByRole("button", { name: "Try the alert again" })).toBeOnTheScreen();
  expect(alert).toHaveBeenCalledTimes(1);
});
