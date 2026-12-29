import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { Chat } from "./Chat";

const health = (photo_check: boolean) =>
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "x", domain: "district", photo_check });

const matched = () => vi.spyOn(client.api, "photo").mockResolvedValue({
  status: "matches", message: "Your photo matches.", label_kind: "recommendation", suggestions: [],
});
const setCamera = (getUserMedia?: () => Promise<unknown>) =>
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: getUserMedia && { getUserMedia } });
const setGeo = (lat = 18.96, lon = 77.13, accuracy = 22) =>
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: { getCurrentPosition: (ok: (p: unknown) => void) => ok({ coords: { latitude: lat, longitude: lon, accuracy } }) },
  });

beforeEach(() => {
  sessionStorage.clear(); localStorage.clear();
  URL.createObjectURL = vi.fn(() => "blob:photo"); URL.revokeObjectURL = vi.fn();
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLMediaElement.prototype.play = vi.fn(async () => {});
});
afterEach(() => {
  setCamera();
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: undefined });
  vi.restoreAllMocks();
});

test("a gallery picture is sent without claiming a place or time, also when photo checks are off", async () => {
  health(false);
  setGeo(18.9612, 77.1314, 18.4);
  const photo = matched();
  render(<Chat />);
  expect(await screen.findByRole("button", { name: "Take a photo" })).toBeInTheDocument();
  await userEvent.upload(screen.getByLabelText("Choose a photo"), new File(["x"], "old.jpg", { type: "image/jpeg" }));
  expect(await screen.findByText("Your photo matches.")).toBeInTheDocument();
  const sent = photo.mock.calls[0][0];
  expect(sent).not.toHaveProperty("lat");
  expect(sent).not.toHaveProperty("captured_at");
  expect(screen.getByText(/place and time not recorded/)).toBeInTheDocument();
});

test("camera capture reads live location + accuracy at capture moment and sends them with photo", async () => {
  health(true);
  setGeo(18.9612, 77.1314, 18.4);
  const photo = matched();
  const stop = vi.fn();
  setCamera(async () => ({ getTracks: () => [{ stop }] }));
  const width = vi.spyOn(HTMLVideoElement.prototype, "videoWidth", "get").mockReturnValue(2);
  vi.spyOn(HTMLVideoElement.prototype, "videoHeight", "get").mockReturnValue(480);
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({ drawImage: vi.fn() } as never);
  vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((cb) => cb(new Blob(["x"], { type: "image/jpeg" })));
  render(<Chat />);
  await userEvent.click(await screen.findByRole("button", { name: "Take a photo" }));
  const shoot = await screen.findByRole("button", { name: "Use this picture" });
  await vi.waitFor(() => expect(HTMLMediaElement.prototype.play).toHaveBeenCalled());
  expect(shoot).toBeDisabled();
  width.mockReturnValue(640);
  fireEvent(document.querySelector("video")!, new Event("resize"));
  await vi.waitFor(() => expect(shoot).toBeEnabled());
  await userEvent.click(shoot);
  expect(await screen.findByText("Your photo matches.")).toBeInTheDocument();
  expect(photo).toHaveBeenCalledWith(expect.objectContaining({
    lat: 18.9612, lon: 77.1314, accuracy_m: 18.4, captured_at: expect.any(String),
  }));
  expect(screen.getByText(/±18 m/)).toBeInTheDocument();
  expect(screen.getByRole("img", { name: "Your photo" })).toHaveAttribute("src", "blob:photo");
  expect(stop).toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("camera denied warns cleanly and still allows submitting without a photo", async () => {
  health(true);
  setCamera(async () => { throw new DOMException("no", "NotAllowedError"); });
  const draftSpy = vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d1", language: "en", description: "Pothole", missing_details: [], follow_up: null, ready_to_confirm: true,
    shield: false, reply_text: "Ready?", category_suggestion: { category_id: "C001", label: "Roads", confidence: 0.9, label_kind: "recommendation" },
    location: { taluka: "Loha", locality: null }, summary_en: "", sentiment: "calm", review_hint: null,
  });
  render(<Chat />);
  await userEvent.click(await screen.findByRole("button", { name: "Take a photo" }));
  expect(await screen.findByText(/camera could not be opened/i)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(await screen.findByText(/submit without a photo/i)).toBeInTheDocument();
  await userEvent.type(screen.getByRole("textbox", { name: "Describe your problem…" }), "Big pothole in Loha");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(draftSpy).toHaveBeenCalled();
});

test("without in-page camera access the phone's own camera app is used (capture=environment)", async () => {
  health(true);
  setCamera();
  const click = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => {});
  render(<Chat />);
  await userEvent.click(await screen.findByRole("button", { name: "Take a photo" }));
  expect((click.mock.contexts[0] as unknown as HTMLInputElement).getAttribute("capture")).toBe("environment");
});
