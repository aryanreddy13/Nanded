import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../api/client";
import { SosPanel } from "./SosPanel";

beforeEach(() => {
  sessionStorage.clear();
  vi.useFakeTimers();
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

test("SOS shows 108/112 from second 0, requires 2s hold, counts down 10s, supports Cancel and Send now", async () => {
  const sosSend = vi.spyOn(client.api, "sosSend").mockResolvedValue({
    state: "sent", sent_to: ["ambulance", "police"], has_location: true, alert_id: 7,
  });
  const sosUpdate = vi.spyOn(client.api, "sosUpdate").mockResolvedValue({
    state: "sent", sent_to: ["ambulance", "police"], has_location: true, alert_id: 7,
  });
  const sosCancel = vi.spyOn(client.api, "sosCancel").mockResolvedValue({
    state: "cancelled", sent_to: ["ambulance", "police"], has_location: true, alert_id: 7, cancelled: true,
  });

  render(<SosPanel lang="en" sessionId="s-sos" spot={{ lat: 19.16, lon: 77.31, accuracy_m: 12 }} />);
  expect(screen.getByRole("link", { name: /108/ })).toHaveAttribute("href", "tel:108");
  expect(screen.getByRole("link", { name: /112/ })).toHaveAttribute("href", "tel:112");
  expect(screen.getByText(/Fire, serious injury, attack, live wire\. Not for potholes or garbage\./)).toBeInTheDocument();

  const btn = screen.getByRole("button", { name: /SOS: life in danger now/ });
  // Release before 2s -> does not start countdown
  fireEvent.pointerDown(btn);
  await act(() => vi.advanceTimersByTimeAsync(1000));
  fireEvent.pointerUp(btn);
  expect(screen.queryByText(/Sending SOS alert in/)).not.toBeInTheDocument();

  // Hold full 2s -> starts 10s countdown -> Cancel stops it without sending
  fireEvent.pointerDown(screen.getByRole("button", { name: /SOS: life in danger now/ }));
  await act(() => vi.advanceTimersByTimeAsync(2050));
  expect(screen.getByText(/Sending SOS alert in 10s/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(sosSend).not.toHaveBeenCalled();

  // Hold 2s again -> click "Send now" -> sends immediately, shows optional Type & Sent by mistake
  fireEvent.pointerDown(screen.getByRole("button", { name: /SOS: life in danger now/ }));
  await act(() => vi.advanceTimersByTimeAsync(2050));
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Send now" })); });
  expect(sosSend).toHaveBeenCalledWith(expect.objectContaining({ session_id: "s-sos", lat: 19.16, lon: 77.31 }));
  expect(screen.getByText(/Alert sent to: ambulance, police/)).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Fire" }));
  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Send these too" })); });
  expect(sosUpdate).toHaveBeenCalledWith(expect.objectContaining({ alert_id: 7, sos_type: "Fire" }));

  await act(async () => { fireEvent.click(screen.getByRole("button", { name: "Sent by mistake" })); });
  expect(sosCancel).toHaveBeenCalledWith(expect.objectContaining({ session_id: "s-sos", alert_id: 7 }));
  expect(screen.getByText(/Cancellation sent\. Your record is kept\./)).toBeInTheDocument();
});

test("SOS countdown stops on pagehide and shows alert not sent yet", async () => {
  const sosSend = vi.spyOn(client.api, "sosSend");
  render(<SosPanel lang="en" sessionId="s-abort" />);
  fireEvent.pointerDown(screen.getByRole("button", { name: /SOS: life in danger now/ }));
  await act(() => vi.advanceTimersByTimeAsync(2050));
  expect(screen.getByText(/Sending SOS alert in 10s/)).toBeInTheDocument();
  act(() => { window.dispatchEvent(new Event("pagehide")); });
  expect(screen.getByText(/Alert not sent yet/)).toBeInTheDocument();
  await act(() => vi.advanceTimersByTimeAsync(11000));
  expect(sosSend).not.toHaveBeenCalled();
});

test("SOS off or failed shows Alert NOT sent. Call 112 or 108.", async () => {
  vi.spyOn(client.api, "sosSend").mockResolvedValue({ state: "off", sent_to: [], has_location: false });
  render(<SosPanel lang="en" sessionId="s-off" spot={{ lat: 19.16, lon: 77.31 }} />);
  fireEvent.pointerDown(screen.getByRole("button", { name: /SOS: life in danger now/ }));
  await act(() => vi.advanceTimersByTimeAsync(2050));
  await act(() => vi.advanceTimersByTimeAsync(10_000));
  expect(screen.getByText("Alert NOT sent. Call 112 or 108.")).toBeInTheDocument();
});
