import AsyncStorage from "@react-native-async-storage/async-storage";
import { fireEvent, screen } from "@testing-library/react-native";
import { router } from "expo-router";
import { Linking } from "react-native";
import Home from "../src/app/index";
import Register from "../src/app/register";
import Track from "../src/app/track";
import { ApiError, api } from "../src/lib/api";
import { citizen } from "../src/lib/citizen";
import { show } from "./helpers";

beforeEach(() => { jest.spyOn(api, "citizenConfig").mockResolvedValue({ enabled: true }); jest.spyOn(api, "health").mockResolvedValue({}); });
afterEach(() => jest.restoreAllMocks());

test("the home page leads to every service, and has no officer login", async () => {
  const go = jest.spyOn(router, "navigate").mockImplementation(() => {});
  const call = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);
  await show(<Home />, "en", null);
  for (const [name, to] of [["Post a complaint", "/register"], ["Track a complaint", "/track"], ["Send a reminder", "/track"], ["Call Seva Sathi", "/call"], ["Ask Sevak", "/sevak"]]) {
    await fireEvent.press(await screen.findByRole("button", { name }));
    expect(go).toHaveBeenLastCalledWith(to);
  }
  await fireEvent.press(screen.getByRole("button", { name: "Call 108 for an ambulance" }));
  expect(call).toHaveBeenCalledWith("tel:108");
  expect(screen.queryByText(/officer login/i)).toBeNull();
});

test("a wrong code is refused, and the right one opens the screen that was wanted", async () => {
  const send = jest.spyOn(api, "citizenCode").mockResolvedValue({ sent: true });
  const login = jest.spyOn(api, "citizenLogin").mockRejectedValueOnce(new ApiError(401, "wrong code"))
    .mockImplementation(async (phone) => citizen.set({ token: "t", expires_at: Date.now() / 1000 + 60, phone }));
  await show(<Track />, "en", null);
  const number = await screen.findByLabelText("Mobile number (+91)");
  await fireEvent.changeText(number, "12345");
  await fireEvent.press(await screen.findByRole("button", { name: "Send code" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/10-digit/);
  expect(send).not.toHaveBeenCalled();
  await fireEvent.changeText(number, "+91 98765 43210");
  await fireEvent.press(screen.getByRole("button", { name: "Send code" }));
  await fireEvent.changeText(await screen.findByLabelText("Code from the SMS"), "000000");
  expect(send).toHaveBeenCalledWith("9876543210");
  await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(/not right/);
  await fireEvent.changeText(screen.getByLabelText("Code from the SMS"), "482913");
  await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByPlaceholderText("NS-000001")).toBeOnTheScreen();
  expect(login).toHaveBeenLastCalledWith("9876543210", "482913");
});

test("the demo login is offered only when the server allows it", async () => {
  await show(<Register />, "en", null);
  await screen.findByRole("button", { name: "Send code" });
  expect(screen.queryByRole("button", { name: /demo/ })).toBeNull();
});

test("a demo citizen gets in without a code, and logging out closes the screen", async () => {
  jest.spyOn(api, "citizenConfig").mockResolvedValue({ enabled: false, demo: true });
  jest.spyOn(api, "citizenDemo").mockImplementation(async () => citizen.set({ token: "t", expires_at: Date.now() / 1000 + 60, phone: "" }));
  await show(<Register />, "en", null);
  await fireEvent.press(await screen.findByRole("button", { name: "Continue without login (demo)" }));
  expect(await screen.findByPlaceholderText("Describe your problem…")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Log out" }));
  expect(await screen.findByText("Log in with your phone")).toBeOnTheScreen();
});

test("a login is remembered until it runs out", async () => {
  await AsyncStorage.setItem("nyaya.citizen", JSON.stringify({ token: "t", expires_at: Date.now() / 1000 + 60, phone: "9876543210" }));
  await citizen.load();
  expect(citizen.get()?.phone).toBe("9876543210");
  await AsyncStorage.setItem("nyaya.citizen", JSON.stringify({ token: "t", expires_at: Date.now() / 1000 - 1, phone: "9876543210" }));
  await citizen.load();
  expect(citizen.get()).toBeNull();
});
