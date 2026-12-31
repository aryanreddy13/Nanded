import { act, cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import App from "./App";
import * as client from "./api/client";

const ME = { token: "t", expires_at: Date.now() / 1000 + 3600, phone: "9876543210" };
const open = (path: string) => { window.history.pushState({}, "", path); render(<App />); };

beforeEach(() => {
  sessionStorage.clear();
  act(() => client.citizen.clear());
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
  vi.spyOn(client.api, "citizenConfig").mockResolvedValue({ enabled: true });
});
afterEach(() => { act(() => client.citizen.clear()); vi.restoreAllMocks(); });

test.each(["Post a complaint", "Track a complaint", "Send a reminder", "Call Seva Sathi"])("%s asks for a login first", async (name) => {
  open("/");
  await userEvent.click(screen.getByRole("link", { name: new RegExp(name) }));
  expect(await screen.findByRole("heading", { name: "Log in with your phone" })).toBeInTheDocument();
  expect(window.location.pathname).toBe("/login");
});

test("calling for help and the department login need no citizen login", () => {
  open("/");
  for (const [n, name] of [["112", "Any emergency"], ["100", "Police"], ["101", "Fire brigade"], ["108", "Ambulance"], ["1077", "Disaster control room"], ["181", "Women's helpline"], ["1098", "Child helpline"]])
    expect(screen.getByRole("link", { name: `${n} ${name}` })).toHaveAttribute("href", `tel:${n}`);
  expect(screen.getByRole("link", { name: "Department login" })).toHaveAttribute("href", "/admin");
});

test("a citizen logs in with the code that was sent and lands where they were going", async () => {
  const send = vi.spyOn(client.api, "citizenCode").mockResolvedValue({ sent: true });
  const login = vi.spyOn(client.api, "citizenLogin").mockRejectedValueOnce(new client.ApiError(401, "wrong code"))
    .mockImplementation(async (phone) => client.citizen.set({ ...ME, phone }));
  open("/track");
  await userEvent.type(await screen.findByLabelText(/Mobile number/), "12345");
  await userEvent.click(screen.getByRole("button", { name: "Send code" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("10-digit");
  expect(send).not.toHaveBeenCalled();
  await userEvent.clear(screen.getByLabelText(/Mobile number/));
  await userEvent.type(screen.getByLabelText(/Mobile number/), "+91 98765 43210");
  await userEvent.click(screen.getByRole("button", { name: "Send code" }));
  expect(send).toHaveBeenCalledWith("9876543210");
  await userEvent.type(await screen.findByLabelText("Code from the SMS"), "000000");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("not right");
  expect(client.citizen.get()).toBeNull();
  await userEvent.clear(screen.getByLabelText("Code from the SMS"));
  await userEvent.type(screen.getByLabelText("Code from the SMS"), "482913");
  await userEvent.click(screen.getByRole("button", { name: "Log in" }));
  expect(await screen.findByPlaceholderText("NS-000001")).toBeInTheDocument();
  expect(login).toHaveBeenLastCalledWith("9876543210", "482913");
  expect(window.location.pathname).toBe("/track");
});

test.each([[403, "verified in the Twilio trial"], [429, "Too many tries"], [503, "Twilio 20003"]])("a refusal (%i) says what is wrong", async (status, text) => {
  vi.spyOn(client.api, "citizenCode").mockRejectedValue(new client.ApiError(status, { message: "x", twilio_code: 20003 }));
  open("/login");
  await userEvent.type(await screen.findByLabelText(/Mobile number/), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Send code" }));
  expect(await screen.findByRole("alert")).toHaveTextContent(text);
});

test("login that is not set up is said plainly", async () => {
  vi.spyOn(client.api, "citizenConfig").mockResolvedValue({ enabled: false });
  open("/login");
  expect(await screen.findByRole("alert")).toHaveTextContent("not set up");
});

test("no one gets in without a code, and a login without a number counts for nothing", async () => {
  act(() => client.citizen.set({ ...ME, phone: "" }));
  open("/track");
  expect(await screen.findByRole("heading", { name: "Log in with your phone" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /demo|without login/i })).not.toBeInTheDocument();
});

test("a login never leads to an address outside the site", () => {
  act(() => client.citizen.set(ME));
  open("/login?next=https://evil.example");
  expect(window.location.pathname).toBe("/citizen");
});

test("logging out closes the citizen pages", async () => {
  act(() => client.citizen.set(ME));
  open("/track");
  expect(screen.getByPlaceholderText("NS-000001")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Log out" }));
  expect(await screen.findByRole("heading", { name: "Log in with your phone" })).toBeInTheDocument();
});

test("the opening screen gives way to the conversation, and the proved number goes with the complaint", async () => {
  act(() => client.citizen.set(ME));
  vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d1", language: "en", description: "Pothole", missing_details: [], follow_up: null, ready_to_confirm: true,
    shield: false, reply_text: "All right?", category_suggestion: null, location: { taluka: "Loha", locality: null },
    summary_en: "", sentiment: "neutral", review_hint: null,
  });
  const submit = vi.spyOn(client.api, "submit").mockResolvedValue({ grievance_id: "NS-000009", status: "ASSIGNED" });
  open("/citizen");
  expect(screen.getByText("You decide if it is fixed")).toBeInTheDocument();
  expect(screen.queryByLabelText(/phone/i)).not.toBeInTheDocument();
  await userEvent.type(screen.getByRole("textbox", { name: "Describe your problem…" }), "Pothole");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  const anonymous = await screen.findByRole("switch", { name: "Keep my details anonymous" });
  expect(anonymous).not.toBeChecked();
  await userEvent.click(anonymous);
  await userEvent.click(await screen.findByRole("button", { name: "Confirm and submit" }));
  expect(submit).toHaveBeenCalledWith(expect.objectContaining({ phone: "9876543210", anonymous: true }));
});

test("the page follows the chosen language", async () => {
  open("/");
  await userEvent.click(screen.getByRole("button", { name: "मराठी" }));
  expect(screen.getByRole("link", { name: "विभाग लॉगिन" })).toBeInTheDocument();
});

test.each(["/", "/login", "/citizen", "/track", "/call", "/sevak", "/admin"])("the language choice is in the header of %s, and nowhere else", async (path) => {
  client.citizen.set({ token: "t", expires_at: Date.now() / 1000 + 3600, phone: "9876543210" });
  open(path);
  const choice = await screen.findByRole("button", { name: "मराठी" });
  expect(choice.closest("header")).not.toBeNull();
});

test("Sevak is in the corner of every citizen page, also before the login", async () => {
  open("/login");
  expect(await screen.findByRole("button", { name: "Ask Sevak" })).toBeInTheDocument();
  for (const page of ["/", "/citizen", "/track", "/call"]) {
    cleanup();
    act(() => client.citizen.set(ME));
    open(page);
    expect(screen.getByRole("button", { name: "Ask Sevak" })).toBeInTheDocument();
  }
});

test("the department login is on the first page only, and nobody switches while logged in", async () => {
  const link = () => screen.queryByRole("link", { name: "Department login" });
  for (const [path, me, shown] of [["/", null, true], ["/login", null, false], ["/sevak", null, false], ["/", ME, false], ["/citizen", ME, false], ["/track", ME, false], ["/call", ME, false]] as const) {
    cleanup();
    act(() => (me ? client.citizen.set(me) : client.citizen.clear()));
    open(path);
    expect(Boolean(link())).toBe(shown);
    expect(Boolean(screen.queryByRole("button", { name: "Log out" }))).toBe(Boolean(me));
  }
});
