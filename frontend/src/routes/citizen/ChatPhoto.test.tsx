import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { Chat } from "./Chat";

const health = (photo_check: boolean) =>
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "x", domain: "district", photo_check });
const file = new File(["x"], "road.jpg", { type: "image/jpeg" });

const matched = () => vi.spyOn(client.api, "photo").mockResolvedValue({
  status: "matches", message: "Your photo matches.", label_kind: "recommendation", suggestions: [],
});
const setCamera = (getUserMedia?: () => Promise<unknown>) =>
  Object.defineProperty(navigator, "mediaDevices", { configurable: true, value: getUserMedia && { getUserMedia } });

beforeEach(() => {
  sessionStorage.clear(); localStorage.clear();
  URL.createObjectURL = vi.fn(() => "blob:photo"); URL.revokeObjectURL = vi.fn();
  HTMLDialogElement.prototype.showModal = function () { this.setAttribute("open", ""); };
  HTMLMediaElement.prototype.play = vi.fn(async () => {});
});
afterEach(() => { setCamera(); vi.restoreAllMocks(); });

test("a photo suggests a category that the citizen picks", async () => {
  health(true);
  const photo = vi.spyOn(client.api, "photo").mockResolvedValue({
    status: "suggested", message: "This is what your photo seems to show.", label_kind: "recommendation",
    suggestions: [{ category_id: "C001", label: "Roads / Potholes", confidence: 0.91, label_kind: "recommendation" }],
  });
  const draft = vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d1", language: "en", description: "C001", missing_details: ["taluka"], follow_up: "?", ready_to_confirm: false,
    shield: false, reply_text: "Which taluka?", category_suggestion: null, location: { taluka: null, locality: null },
    summary_en: "", sentiment: "calm", review_hint: null,
  });
  render(<Chat />);
  await userEvent.upload(await screen.findByLabelText("Choose a photo"), file);
  expect(photo).toHaveBeenCalledWith(expect.objectContaining({ photo: file, language: "en", draft_id: undefined }));
  expect(await screen.findByText(/photo seems to show/)).toBeInTheDocument();
  expect(draft).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: /Roads \/ Potholes.*91%/ }));
  expect(draft).toHaveBeenCalledWith(expect.objectContaining({ text: "C001" }));
  expect(await screen.findByText("Which taluka?")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /91%/ })).not.toBeInTheDocument();
});

test("a photo that agrees with the draft offers nothing to pick", async () => {
  health(true);
  vi.spyOn(client.api, "photo").mockResolvedValue({
    status: "matches", message: "Your photo matches.", label_kind: "recommendation",
    suggestions: [{ category_id: "C001", label: "Roads / Potholes", confidence: 0.91, label_kind: "recommendation" }],
  });
  render(<Chat />);
  await userEvent.upload(await screen.findByLabelText("Choose a photo"), file);
  expect(await screen.findByText("Your photo matches.")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Potholes.*91%/ })).not.toBeInTheDocument();
});

test("no photo button when the server has photo checks off", async () => {
  const h = health(false);
  render(<Chat />);
  await vi.waitFor(() => expect(h).toHaveBeenCalled());
  expect(screen.queryByLabelText("Choose a photo")).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Take a photo" })).not.toBeInTheDocument();
});

test("a photo taken with the computer's camera is checked, shown, and the camera is switched off", async () => {
  health(true);
  const photo = matched();
  const stop = vi.fn();
  setCamera(async () => ({ getTracks: () => [{ stop }] }));
  const width = vi.spyOn(HTMLVideoElement.prototype, "videoWidth", "get").mockReturnValue(2); // no picture yet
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
  expect(photo.mock.calls[0][0].photo.type).toBe("image/jpeg");
  expect(screen.getByRole("img", { name: "Your photo" })).toHaveAttribute("src", "blob:photo");
  expect(stop).toHaveBeenCalled();
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
});

test("a blocked camera says so and still lets the citizen choose a photo", async () => {
  health(true);
  setCamera(async () => { throw new DOMException("no", "NotAllowedError"); });
  render(<Chat />);
  await userEvent.click(await screen.findByRole("button", { name: "Take a photo" }));
  expect(await screen.findByText(/camera could not be opened/i)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(screen.getByLabelText("Choose a photo")).toBeInTheDocument();
});

test("without in-page camera access the phone's own camera app is used", async () => {
  health(true);
  setCamera();
  const click = vi.spyOn(HTMLInputElement.prototype, "click").mockImplementation(() => {});
  render(<Chat />);
  await userEvent.click(await screen.findByRole("button", { name: "Take a photo" }));
  expect((click.mock.contexts[0] as unknown as HTMLInputElement).getAttribute("capture")).toBe("environment");
});
