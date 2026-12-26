import { act, fireEvent, screen } from "@testing-library/react-native";
import { AppState, Linking } from "react-native";
import { SosPanel } from "../src/components/SosPanel";
import { api } from "../src/lib/api";
import { show } from "./helpers";

beforeEach(() => { jest.useFakeTimers(); });
afterEach(() => { jest.useRealTimers(); jest.restoreAllMocks(); });

test("SOS shows 108/112, holds 2s -> 10s countdown, supports Cancel/Send now, optional details, and Sent by mistake", async () => {
  const sosSend = jest.spyOn(api, "sosSend").mockResolvedValue({ state: "sent", sent_to: ["ambulance", "police"], has_location: true, alert_id: 9 });
  const sosUpdate = jest.spyOn(api, "sosUpdate").mockResolvedValue({ state: "sent", sent_to: ["ambulance", "police"], has_location: true, alert_id: 9 });
  const sosCancel = jest.spyOn(api, "sosCancel").mockResolvedValue({ state: "cancelled", sent_to: ["ambulance", "police"], has_location: true, alert_id: 9, cancelled: true });
  const open = jest.spyOn(Linking, "openURL").mockResolvedValue(undefined);

  await show(<SosPanel sessionId="mob-sos" spot={{ lat: 19.16, lon: 77.31, accuracy_m: 15 }} />);
  await fireEvent.press(screen.getByRole("button", { name: "Call 108 for an ambulance" }));
  expect(open).toHaveBeenCalledWith("tel:108");
  expect(screen.getByText(/Fire, serious injury, attack, live wire\. Not for potholes or garbage\./)).toBeOnTheScreen();

  const btn = screen.getByRole("button", { name: "SOS: life in danger now" });
  expect(btn).toHaveStyle({ width: 164, height: 164, borderRadius: 82 });
  await fireEvent(btn, "pressIn");
  await act(async () => { jest.advanceTimersByTime(1000); });
  await fireEvent(btn, "pressOut");
  expect(screen.queryByText(/Sending SOS alert in/)).toBeNull();

  await fireEvent(screen.getByRole("button", { name: "SOS: life in danger now" }), "pressIn");
  await act(async () => { jest.advanceTimersByTime(2050); });
  expect(screen.getByText(/Sending SOS alert in 10s/)).toBeOnTheScreen();

  await fireEvent.press(screen.getByRole("button", { name: "Send now" }));
  expect(sosSend).toHaveBeenCalledWith(expect.objectContaining({ session_id: "mob-sos", lat: 19.16, lon: 77.31 }));
  expect(screen.getByText(/Alert sent to: ambulance, police/)).toBeOnTheScreen();

  await fireEvent.press(screen.getByRole("button", { name: "Fire" }));
  await fireEvent.press(screen.getByRole("button", { name: "Send these too" }));
  expect(sosUpdate).toHaveBeenCalledWith(expect.objectContaining({ alert_id: 9, sos_type: "Fire" }));

  await fireEvent.press(screen.getByRole("button", { name: "Sent by mistake" }));
  expect(sosCancel).toHaveBeenCalledWith(expect.objectContaining({ session_id: "mob-sos", alert_id: 9 }));
  expect(screen.getByText(/Cancellation sent\. Your record is kept\./)).toBeOnTheScreen();
});

test("SOS countdown stops when app goes to background and tells user alert is not sent yet", async () => {
  let handler: ((state: string) => void) | undefined;
  jest.spyOn(AppState, "addEventListener").mockImplementation((_ev, fn) => {
    handler = fn as (state: string) => void;
    return { remove: jest.fn() } as never;
  });
  const sosSend = jest.spyOn(api, "sosSend");

  await show(<SosPanel sessionId="mob-bg" />);
  await fireEvent(screen.getByRole("button", { name: "SOS: life in danger now" }), "pressIn");
  await act(async () => { jest.advanceTimersByTime(2050); });
  expect(screen.getByText(/Sending SOS alert in 10s/)).toBeOnTheScreen();

  await act(async () => { handler?.("background"); });
  expect(screen.getByText(/Alert not sent yet/)).toBeOnTheScreen();
  await act(async () => { jest.advanceTimersByTime(11000); });
  expect(sosSend).not.toHaveBeenCalled();
});

test("SOS off or failed shows Alert NOT sent. Call 112 or 108.", async () => {
  jest.spyOn(api, "sosSend").mockResolvedValue({ state: "off", sent_to: [], has_location: false });
  await show(<SosPanel sessionId="mob-off" />);
  await fireEvent(screen.getByRole("button", { name: "SOS: life in danger now" }), "pressIn");
  await act(async () => { jest.advanceTimersByTime(2050); });
  await act(async () => { jest.advanceTimersByTime(10_000); });
  expect(screen.getByText("Alert NOT sent. Call 112 or 108.")).toBeOnTheScreen();
});
