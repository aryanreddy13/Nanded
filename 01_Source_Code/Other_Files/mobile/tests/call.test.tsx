import { fireEvent, screen } from "@testing-library/react-native";
import { Linking } from "react-native";
import Page, { Call } from "../src/app/call";
import { ApiError, api } from "../src/lib/api";
import { show } from "./helpers";

jest.mock("expo-router", () => ({
  router: { push: jest.fn(), back: jest.fn(), navigate: jest.fn() },
}));

beforeEach(() => {
  jest.spyOn(api, "callbackInfo").mockResolvedValue({ enabled: true, whatsapp: null });
  jest.spyOn(api, "callbackMine").mockResolvedValue({ state: "none" });
});
afterEach(() => jest.restoreAllMocks());

test("Seva Sathi is reached in three ways: call back, helpline and WhatsApp chat", async () => {
  const open = jest.spyOn(Linking, "openURL").mockResolvedValue();
  await show(<Call />);
  for (const name of ["Call Back", "Call Helpline", "WhatsApp Chat"]) expect(await screen.findByRole("header", { name })).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "+91 80642 78961" }));
  expect(open).toHaveBeenLastCalledWith("tel:+918064278961");
  await fireEvent.press(screen.getByRole("button", { name: "Open WhatsApp" }));
  expect(open).toHaveBeenLastCalledWith("https://wa.me/918421861799?text=hi");
  expect(screen.queryByText(/Talk Online|Call Me Now/)).toBeNull();
  for (const name of ["Start Voice Call", "Use simulated call (fallback)"]) expect(screen.queryByRole("button", { name })).toBeNull();
});

test("the phone is called after consent, once, without a browser", async () => {
  const open = jest.spyOn(Linking, "openURL").mockClear();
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
  expect(open).not.toHaveBeenCalled();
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
