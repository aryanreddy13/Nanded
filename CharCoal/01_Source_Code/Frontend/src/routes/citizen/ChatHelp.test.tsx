import { act, render, renderHook, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { useLang } from "../../i18n/useLang";
import { Chat } from "./Chat";

const base: client.Draft = {
  draft_id: "d1", language: "en", description: "heart attack", missing_details: [], follow_up: null, ready_to_confirm: false,
  shield: false, reply_text: "Help has been alerted.", reply_ref: "reply:0", category_suggestion: null,
  location: { taluka: null, locality: null }, summary_en: "", sentiment: "distressed", review_hint: null,
};
const setPosition = (found: boolean) => Object.defineProperty(navigator, "geolocation", { configurable: true, value: {
  getCurrentPosition: (ok: (p: unknown) => void, no: () => void) =>
    setTimeout(() => (found ? ok({ coords: { latitude: 19.1, longitude: 77.3, accuracy: 20 } }) : no()), 0),
} });
function speakIn(lang: client.Lang) {
  const { result, unmount } = renderHook(() => useLang());
  act(() => result.current[1](lang));
  unmount();
}

beforeEach(() => {
  sessionStorage.clear(); localStorage.clear();
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "x", domain: "district", photo_check: false });
  HTMLMediaElement.prototype.play = vi.fn(async () => {});
});
afterEach(() => { Object.defineProperty(navigator, "geolocation", { configurable: true, value: undefined }); vi.restoreAllMocks(); });

const say = (text: string) => userEvent.type(screen.getAllByRole("textbox")[0], `${text}{Enter}`);

test("a heart attack shows who to call and sends the location, and asks no question", async () => {
  setPosition(true);
  vi.spyOn(client.api, "draft").mockResolvedValue({ ...base, emergency: true, help: { state: "sent", sent_to: ["ambulance", "police"], has_location: false } });
  const alert = vi.spyOn(client.api, "emergency").mockResolvedValue({ state: "sent", sent_to: ["ambulance", "police"], has_location: true });
  render(<Chat />);
  await say("heart attack");
  const [call] = await screen.findAllByRole("link", { name: /108/ });
  expect(call).toHaveAttribute("href", "tel:108");
  expect(screen.getAllByRole("link", { name: /112/ })[0]).toHaveAttribute("href", "tel:112");
  expect(screen.queryByRole("button", { name: /confirm/i })).not.toBeInTheDocument();
  await waitFor(() => expect(alert).toHaveBeenCalledWith(expect.objectContaining({ draft_id: "d1", lat: 19.1, lon: 77.3 })));
  expect((await screen.findAllByText("Your location was sent.")).length).toBeGreaterThan(0);
  expect(alert).toHaveBeenCalledTimes(1);
});

test("a failed alert is never shown as sent", async () => {
  setPosition(false);
  vi.spyOn(client.api, "emergency").mockResolvedValue({ state: "failed", sent_to: [], has_location: false });
  vi.spyOn(client.api, "draft").mockResolvedValue({ ...base, emergency: true, help: { state: "failed", sent_to: [], has_location: false } });
  render(<Chat />);
  await say("heart attack");
  expect((await screen.findAllByText(/Alert NOT sent\. Call 112 or 108\./)).length).toBeGreaterThan(0);
  expect(screen.queryByText(/Alert sent to/)).not.toBeInTheDocument();
});

test("a location that arrives after the question answers it", async () => {
  setPosition(true);
  const draft = vi.spyOn(client.api, "draft")
    .mockResolvedValueOnce({ ...base, description: "pothole", missing_details: ["taluka"], reply_text: "Which taluka?" })
    .mockResolvedValue({ ...base, description: "pothole", ready_to_confirm: true, reply_text: "Is this right?", reply_ref: "reply:1", location: { taluka: "Loha", locality: null }, place_from_device: true, place_text: "Loha" });
  render(<Chat />);
  await say("pothole");
  expect(await screen.findByText("Is this right?")).toBeInTheDocument();
  expect(draft).toHaveBeenCalledTimes(2);
  expect(draft).toHaveBeenLastCalledWith(expect.objectContaining({ text: "", draft_id: "d1", lat: 19.1, lon: 77.3 }));
  expect(screen.getAllByText("From your phone's location").length).toBeGreaterThan(0);
});

test("changing the language changes every line already on the page, once", async () => {
  const draft = { ...base, description: "pothole", ready_to_confirm: true, reply_text: "Is this right?" };
  vi.spyOn(client.api, "draft").mockResolvedValue(draft);
  const change = vi.spyOn(client.api, "language").mockResolvedValue({
    draft: { ...draft, language: "hi" }, labels: {}, words: { pothole: "गड्ढा" }, replies: { "reply:0": { text: "क्या यह सही है?", audio_url: "/api/tts?text_id=1" } },
  });
  render(<Chat />);
  await say("pothole");
  await screen.findByText("Is this right?");
  speakIn("hi");
  expect(await screen.findByText("क्या यह सही है?")).toBeInTheDocument();
  expect(screen.queryByText("Is this right?")).not.toBeInTheDocument();
  expect(screen.queryByText("pothole")).not.toBeInTheDocument();
  expect(screen.getAllByText("गड्ढा").length).toBeGreaterThan(0);
  expect(change).toHaveBeenCalledTimes(1);
  expect(change).toHaveBeenCalledWith(expect.objectContaining({ language: "hi", refs: ["reply:0"] }));
});

test("the citizen is never asked to send the alert; only one that failed can be tried again", async () => {
  setPosition(false);
  const none = { ...base, emergency: true };
  const spy = vi.spyOn(client.api, "draft").mockResolvedValue(none);
  vi.spyOn(client.api, "emergency").mockResolvedValue({ state: "failed", sent_to: [], has_location: false });
  const { unmount } = render(<Chat />);
  await say("accidents happen here");
  await screen.findAllByRole("link", { name: /108/ });
  expect(screen.queryByRole("button", { name: /alert/i })).not.toBeInTheDocument();
  unmount(); sessionStorage.clear(); localStorage.clear();
  spy.mockResolvedValue({ ...none, help: { state: "failed", sent_to: [], has_location: false } });
  render(<Chat />);
  await say("heart attack");
  await waitFor(() => expect(client.api.emergency).toHaveBeenCalledTimes(1)); // tried again by itself, also without a place
  expect((await screen.findAllByRole("button", { name: "Try the alert again" })).length).toBeGreaterThan(0);
});
