import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { Chat } from "./Chat";
import * as client from "../../api/client";

test("Chat sends language with message", async () => {
  const spy = vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d1", language: "mr", description: "x", missing_details: ["taluka"], follow_up: "?", ready_to_confirm: false,
    shield: false, reply_text: "कोणता तालुका?", category_suggestion: null, location: { taluka: null, locality: null },
    urgency: "medium", summary_en: "", sentiment: "calm", review_hint: null,
  });
  render(<Chat />);
  await userEvent.click(screen.getByRole("button", { name: "मराठी" }));
  await userEvent.type(screen.getByRole("textbox"), "रस्त्यावर खड्डे");
  await userEvent.click(screen.getByRole("button", { name: /send|पाठवा/i }));
  expect(spy).toHaveBeenCalledWith(expect.objectContaining({ text: "रस्त्यावर खड्डे", language: "mr" }));
  expect(await screen.findByText("कोणता तालुका?")).toBeInTheDocument();
});

test("Chat previews audio before sending and renders citizen + assistant custom players", async () => {
  Object.defineProperty(URL, "createObjectURL", { writable: true, value: vi.fn(() => "blob:mock-citizen-audio") });
  Object.defineProperty(URL, "revokeObjectURL", { writable: true, value: vi.fn() });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());

  const spy = vi.spyOn(client.api, "draftAudio").mockResolvedValue({
    draft_id: "d2", language: "mr", description: "pothole", missing_details: ["taluka"], follow_up: "?", ready_to_confirm: false,
    shield: false, reply_text: "कोणता तालुका?", category_suggestion: null, location: { taluka: null, locality: null },
    urgency: "medium", summary_en: "", sentiment: "calm", review_hint: null, transcript: "खड्डे", reply_audio_b64: "SUQz",
  });
  render(<Chat />);
  const fileInput = screen.getByLabelText(/voice file/i) as HTMLInputElement;
  const file = new File(["RIFF"], "voice.wav", { type: "audio/wav" });
  await userEvent.upload(fileInput, file);

  // Preview step appears before sending
  expect(screen.getByText(/voice preview/i)).toBeInTheDocument();
  expect(spy).not.toHaveBeenCalled();

  await userEvent.click(screen.getByRole("button", { name: /send recording/i }));
  expect(spy).toHaveBeenCalled();
  expect(await screen.findByText(/कोणता तालुका/)).toBeInTheDocument();
  const audios = Array.from(document.querySelectorAll("audio"));
  expect(audios.some((a) => a.getAttribute("src") === "blob:mock-citizen-audio")).toBe(true);
  expect(audios.some((a) => a.getAttribute("src") === "data:audio/mp3;base64,SUQz")).toBe(true);
});
