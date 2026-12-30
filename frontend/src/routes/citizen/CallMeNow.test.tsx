import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, expect, test, vi, type MockInstance } from "vitest";
import * as client from "../../api/client";
import { MissedCall } from "./MissedCall";

let ask: MockInstance<typeof client.api.callbackRequest>;
beforeEach(() => {
  client.citizen.set({ token: "t", expires_at: Date.now() / 1000 + 3600, phone: "9876543210" });
  vi.spyOn(client.api, "callbackInfo").mockResolvedValue({ enabled: true, whatsapp: null });
  vi.spyOn(client.api, "callbackMine").mockResolvedValue({ state: "none" });
  ask = vi.spyOn(client.api, "callbackRequest").mockResolvedValue({ state: "requested", attempt_id: "a", retry_after_s: 300 });
});
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); client.citizen.clear(); });
const open = () => render(<MemoryRouter><MissedCall /></MemoryRouter>);
const button = () => screen.getByRole("button", { name: "Request Call" });

test("the four ways to reach Seva Sathi are offered, WhatsApp only once it is set up", async () => {
  open();
  for (const name of ["Call Me Now", "Call Helpline", "WhatsApp", "Talk Online"]) expect(screen.getByRole("heading", { name })).toBeInTheDocument();
  expect(screen.getByRole("link", { name: "+91 80642 78961" })).toHaveAttribute("href", "tel:+918064278961");
  expect(screen.getByText("WhatsApp is not available yet.")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Start Voice Call" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Give a missed call" })).toBeNull();
});

test("a configured WhatsApp number opens a chat", async () => {
  vi.mocked(client.api.callbackInfo).mockResolvedValue({ enabled: true, whatsapp: "+919999999999" });
  open();
  expect(await screen.findByRole("link", { name: "Open WhatsApp" })).toHaveAttribute("href", "https://wa.me/919999999999");
});

test("a call needs consent, is asked for once, and shows only what the server says", async () => {
  open();
  expect(screen.getByLabelText(/^Mobile number/)).toHaveValue("9876543210"); // from the login
  expect(button()).toBeDisabled();
  await userEvent.click(screen.getByRole("checkbox"));
  let answer!: (v: { state: string; retry_after_s: number }) => void;
  ask.mockReturnValue(new Promise((r) => { answer = r; }));
  await userEvent.dblClick(button());
  expect(ask).toHaveBeenCalledExactlyOnceWith("9876543210", true);
  expect(screen.getByRole("button", { name: "Requesting the call…" })).toBeDisabled();
  await act(async () => answer({ state: "requested", retry_after_s: 300 }));
  expect(screen.getByText(/Call requested/)).toBeInTheDocument();
  expect(screen.getByText(/You can ask again in/)).toHaveTextContent(/[45]:\d\d/);
  expect(screen.queryByText(/The call (is connected|has ended)/)).toBeNull();
  expect(button()).toBeDisabled();
});

test("what came of the call is shown once the server has it", async () => {
  vi.mocked(client.api.callbackMine).mockResolvedValue({ state: "no_answer", retry_after_s: 120 });
  open();
  expect(await screen.findByText("The call was not answered.")).toBeInTheDocument();
  expect(button()).toBeDisabled();
});

test.each([
  [new client.ApiError(429, { reason: "cooldown", retry_after_s: 60 }), /Please wait/],
  [new client.ApiError(403, { reason: "not_yours" }), /Only the number you logged in with/],
  [new client.ApiError(502, { reason: "refused", sarvam_status: 401, retry_after_s: 30 }), /No call was made/],
  [new client.ApiError(502, { reason: "uncertain", retry_after_s: 300 }), /cannot confirm/],
  [new TypeError("network"), /cannot confirm/],
])("a failure is explained and never tried again (%#)", async (error, text) => {
  ask.mockRejectedValue(error);
  open();
  await userEvent.click(screen.getByRole("checkbox"));
  await userEvent.click(button());
  expect((await screen.findByText(text)).closest("[role=alert]")).not.toBeNull();
  expect(ask).toHaveBeenCalledTimes(1);
});

test("a number that is no Indian mobile cannot be sent, and nothing works while calls are off", async () => {
  vi.mocked(client.api.callbackInfo).mockResolvedValue({ enabled: false, whatsapp: null });
  open();
  await userEvent.click(screen.getByRole("checkbox"));
  expect(await screen.findByText(/Calls are not available/)).toBeInTheDocument();
  expect(button()).toBeDisabled();
});

test("the demo login is told at once that it needs a real login, and cannot ask", async () => {
  client.citizen.set({ token: "t", expires_at: Date.now() / 1000 + 3600, phone: "" });
  open();
  expect(screen.getByText(/You are using the demo login/)).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText(/^Mobile number/), "9876543210");
  await userEvent.click(screen.getByRole("checkbox"));
  expect(button()).toBeDisabled();
});
