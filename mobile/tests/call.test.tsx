jest.mock("expo-audio", () => ({
  requestRecordingPermissionsAsync: jest.fn(async () => ({ granted: true })),
  setAudioModeAsync: jest.fn(async () => {}),
}));

import { fireEvent, screen } from "@testing-library/react-native";
import * as Audio from "expo-audio";
import { Linking } from "react-native";
import Page, { Call } from "../src/app/call";
import { ApiError, api } from "../src/lib/api";
import { play } from "../src/lib/audio";
import { show } from "./helpers";

jest.mock("react-native-webview", () => {
  const React = require("react");
  const { View } = require("react-native");
  return {
    WebView: React.forwardRef((props: { testID?: string }, _ref: unknown) =>
      React.createElement(View, { testID: props.testID ?? "mock-webview" })),
  };
});

jest.mock("expo-router", () => ({
  router: { push: jest.fn(), back: jest.fn(), navigate: jest.fn() },
  useFocusEffect: jest.fn(),
}));

beforeEach(() => {
  jest.spyOn(api, "callbackInfo").mockResolvedValue({ enabled: true, whatsapp: null });
  jest.spyOn(api, "callbackMine").mockResolvedValue({ state: "none" });
});
afterEach(() => jest.restoreAllMocks());

async function openFallback() {
  await fireEvent.press(await screen.findByRole("button", { name: "Use simulated call (fallback)" }));
}

async function ring() {
  await openFallback();
  expect((await screen.findByLabelText("Your phone number")).props.value).toBe("9876543210"); // from the login
  await fireEvent.press(screen.getByRole("button", { name: "Give a missed call" }));
}

test("Start Voice Call requests mic permission, creates a session, and renders embedded WebView", async () => {
  const perm = jest.spyOn(Audio, "requestRecordingPermissionsAsync").mockResolvedValue({ granted: true } as Awaited<ReturnType<typeof Audio.requestRecordingPermissionsAsync>>);
  const fetchSpy = jest.spyOn(globalThis, "fetch").mockResolvedValue({
    ok: true,
    json: async () => ({
      session_id: "s-live",
      call_url: "https://voice.example/voice/mobile/call/s-live",
      expires_in_s: 300,
    }),
  } as Response);
  await show(<Call />);
  expect(await screen.findByText("Talk to Seva Sathi")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Start Voice Call" }));
  expect(perm).toHaveBeenCalled();
  expect(fetchSpy).toHaveBeenCalledWith(
    expect.stringMatching(/\/voice\/mobile\/session$/),
    expect.objectContaining({ method: "POST", body: JSON.stringify({ language: "en" }) }),
  );
  expect(await screen.findByTestId("seva-sathi-webview")).toBeOnTheScreen();
});

test("Denied microphone permission shows error without opening WebView", async () => {
  jest.spyOn(Audio, "requestRecordingPermissionsAsync").mockResolvedValue({ granted: false } as Awaited<ReturnType<typeof Audio.requestRecordingPermissionsAsync>>);
  const fetchSpy = jest.spyOn(globalThis, "fetch");
  await show(<Call />);
  await fireEvent.press(await screen.findByRole("button", { name: "Start Voice Call" }));
  expect(await screen.findByRole("alert")).toBeOnTheScreen();
  expect(fetchSpy).not.toHaveBeenCalled();
  expect(screen.queryByTestId("seva-sathi-webview")).toBeNull();
});

test("a call is answered, confirmed and its status heard", async () => {
  jest.spyOn(api, "missedCall").mockResolvedValue({ session_id: "s1", prompt: "What is the problem?", prompt_audio_b64: "QUJD" });
  const turn = jest.spyOn(api, "callTurn")
    .mockResolvedValueOnce({ submitted: false, ready_to_confirm: true, reply_text: "Shall I send it?", reply_audio_b64: null })
    .mockResolvedValueOnce({ submitted: true, reply_text: "Registered.", reply_audio_b64: null, grievance_id: "NS-000011" });
  jest.spyOn(api, "callStatus").mockResolvedValue({ status_text: "It is with the department.", status_audio_b64: null });
  await show(<Call />);
  await ring();
  expect(await screen.findByText("What is the problem?")).toBeOnTheScreen();
  expect(play).toHaveBeenCalledWith({ b64: "QUJD" });
  await fireEvent.changeText(screen.getByLabelText("Type instead of speaking"), "pothole in Loha");
  await fireEvent.press(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("pothole in Loha")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Confirm and submit" }));
  expect(await screen.findByText("NS-000011")).toBeOnTheScreen();
  expect(turn).toHaveBeenLastCalledWith("s1", "en", { confirm: true });
  await fireEvent.press(screen.getByRole("button", { name: "Hear the status" }));
  expect(await screen.findByText("It is with the department.")).toBeOnTheScreen();
});

test("changing the language repeats the question in it", async () => {
  jest.spyOn(api, "missedCall").mockResolvedValue({ session_id: "s1", prompt: "What is the problem?", prompt_audio_b64: null });
  const change = jest.spyOn(api, "callLanguage").mockResolvedValue({ session_id: "s1", prompt: "समस्या क्या है?", prompt_audio_b64: null });
  await show(<Call />);
  await ring();
  await screen.findByText("What is the problem?");
  await fireEvent.press(screen.getByRole("button", { name: "हिंदी" }));
  expect(await screen.findByText("समस्या क्या है?")).toBeOnTheScreen();
  expect(screen.queryByText("What is the problem?")).toBeNull();
  expect(change).toHaveBeenCalledWith("s1", "hi", ["welcome"]);
});

test("a wrong number is explained", async () => {
  jest.spyOn(api, "missedCall").mockRejectedValue(new ApiError(422, []));
  await show(<Call />);
  await ring();
  expect(await screen.findByRole("alert")).toHaveTextContent("Enter a 10-digit Indian mobile number.");
});

test("without a live voice service talking online says so, and the built-in call is still there", async () => {
  await show(<Call live={false} />);
  expect(await screen.findByText("Talking online is not available on this phone right now.")).toBeOnTheScreen();
  expect(screen.queryByRole("button", { name: "Start Voice Call" })).toBeNull();
  await openFallback();
  expect(await screen.findByRole("button", { name: "Give a missed call" })).toBeEnabled();
});

test("Seva Sathi is reached in four ways", async () => {
  const open = jest.spyOn(Linking, "openURL").mockResolvedValue();
  await show(<Call />);
  for (const name of ["Call Me Now", "Call Helpline", "WhatsApp", "Talk Online"]) expect(await screen.findByRole("header", { name })).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "+91 80642 78961" }));
  expect(open).toHaveBeenCalledWith("tel:+918064278961");
  expect(screen.getByText("WhatsApp is not available yet.")).toBeOnTheScreen();
});

test("the phone is called after consent, once, without microphone or browser", async () => {
  const perm = jest.spyOn(Audio, "requestRecordingPermissionsAsync").mockClear(), open = jest.spyOn(Linking, "openURL").mockClear();
  const ask = jest.spyOn(api, "callbackRequest").mockResolvedValue({ state: "requested", attempt_id: "a", retry_after_s: 300 });
  await show(<Call />);
  expect((await screen.findByLabelText("Mobile number")).props.value).toBe("9876543210"); // from the login
  expect(screen.getByRole("button", { name: "Request Call" })).toBeDisabled();
  await fireEvent.press(screen.getByRole("checkbox"));
  await fireEvent.press(screen.getByRole("button", { name: "Request Call" }));
  expect(await screen.findByText(/Call requested/)).toBeOnTheScreen();
  expect(screen.getByText(/You can ask again in [45]:/)).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Request Call" }));
  expect(ask.mock.calls).toEqual([["9876543210", true]]);
  expect(perm).not.toHaveBeenCalled();
  expect(open).not.toHaveBeenCalled();
  expect(screen.queryByTestId("seva-sathi-webview")).toBeNull();
});

test("a call that failed is explained", async () => {
  jest.spyOn(api, "callbackRequest").mockRejectedValue(new ApiError(502, { reason: "refused", sarvam_status: 401, retry_after_s: 30 }));
  await show(<Call />);
  await fireEvent.press(await screen.findByRole("checkbox"));
  await fireEvent.press(screen.getByRole("button", { name: "Request Call" }));
  expect(await screen.findByText(/No call was made/)).toBeOnTheScreen();
});

test("calling needs a login", async () => {
  jest.spyOn(api, "citizenConfig").mockResolvedValue({ enabled: true });
  await show(<Page />, "en", null);
  expect(await screen.findByText("Log in with your phone")).toBeOnTheScreen();
});

test("the demo login is told at once that Call Me Now needs a real login", async () => {
  await show(<Call />, "en", "");
  expect(await screen.findByText(/You are using the demo login/)).toBeOnTheScreen();
});
