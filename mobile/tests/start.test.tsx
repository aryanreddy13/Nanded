import { act, fireEvent, screen } from "@testing-library/react-native";
import { Text } from "react-native";
import { Start } from "../src/components/Start";
import { api } from "../src/lib/api";
import { citizen } from "../src/lib/citizen";
import { officer } from "../src/lib/officer";
import { staff } from "../src/lib/staff";
import { show } from "./helpers";

const app = <Start><Text>The citizen's app</Text></Start>;
beforeEach(() => {
  jest.spyOn(api, "citizenConfig").mockResolvedValue({ enabled: true, demo: false });
  jest.spyOn(staff, "queue").mockResolvedValue([]);
  jest.spyOn(staff, "newTasks").mockResolvedValue({ latest: 0, tasks: [] });
});
afterEach(async () => { await act(() => { officer.clear(); citizen.clear(); }); jest.restoreAllMocks(); });

test("the app opens with a login and shows nothing else before it", async () => {
  await show(app, "en", null);
  expect(await screen.findByText("Log in with your phone")).toBeOnTheScreen();
  expect(screen.queryByText("The citizen's app")).toBeNull();
  expect(screen.getByText(/108/)).toBeOnTheScreen(); // calling for help never needs a login
  await act(() => citizen.set({ token: "t", expires_at: Date.now() / 1000 + 3600, phone: "9876543210" }));
  expect(await screen.findByText("The citizen's app")).toBeOnTheScreen();
  await act(() => citizen.clear());
  expect(await screen.findByText("Log in with your phone")).toBeOnTheScreen();
});

test("Sevak answers before the login too, and leads back to it", async () => {
  await show(app, "en", null);
  await fireEvent.press(await screen.findByRole("button", { name: "Ask Sevak" }));
  expect(await screen.findByLabelText("Ask Sevak (typed chat only)…")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Log in with your phone" }));
  expect(await screen.findByLabelText(/\+91/)).toBeOnTheScreen();
});

test("an officer chooses the officer login and gets only the own work", async () => {
  jest.spyOn(api, "officerLogin").mockImplementation(async (id) => { officer.set({ token: "tok", officer_id: id, name: "Ravi", department_id: "D001", level: 1 }); return undefined as never; });
  await show(app, "en", null);
  await fireEvent.press(await screen.findByRole("tab", { name: "Officer" }));
  await fireEvent.changeText(screen.getByLabelText("Officer ID"), "d001-o2");
  await fireEvent.changeText(screen.getByLabelText("Password"), "secret-pw");
  await fireEvent.press(screen.getByRole("button", { name: "Log in" }));
  expect(api.officerLogin).toHaveBeenCalledWith("D001-O2", "secret-pw");
  expect(await screen.findByText("My cases")).toBeOnTheScreen();
  expect(screen.queryByText("The citizen's app")).toBeNull();
  await fireEvent.press(screen.getByRole("button", { name: "Log out" }));
  expect(await screen.findByLabelText("Officer ID")).toBeOnTheScreen(); // back to the same login
});
