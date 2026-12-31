import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as wav from "../../utils/wavRecorder";
import { LangPicker } from "../../components/LangPicker";
import { Chat } from "./Chat";
import * as client from "../../api/client";

beforeEach(() => { sessionStorage.clear(); localStorage.clear(); });
afterEach(() => {
  Object.defineProperty(navigator, "geolocation", { configurable: true, value: undefined });
  delete (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition;
  vi.restoreAllMocks();
});

test("Chat sends language with message and has no category dropdown or file upload", async () => {
  const spy = vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d1", language: "mr", description: "x", missing_details: ["taluka"], follow_up: "?", ready_to_confirm: false,
    shield: false, reply_text: "कोणता तालुका?", category_suggestion: null, location: { taluka: null, locality: null },
    summary_en: "", sentiment: "calm", review_hint: null,
  });
  render(<><LangPicker /><Chat /></>);
  expect(document.querySelector('input[type="file"][accept="audio/*"]')).toBeNull();
  expect(document.querySelector("select")).toBeNull();
  await userEvent.click(screen.getByRole("button", { name: "मराठी" }));
  await userEvent.type(screen.getByRole("textbox", { name: /तुमची समस्या सांगा/i }), "रस्त्यावर खड्डे");
  await userEvent.click(screen.getByRole("button", { name: /पाठवा/i }));
  expect(spy).toHaveBeenCalledWith(expect.objectContaining({ text: "रस्त्यावर खड्डे", language: "mr" }));
  expect(await screen.findByText("कोणता तालुका?")).toBeInTheDocument();
});

test("weak location asks taluka and landmark and appends them to submission, and speech-to-text fills textbox", async () => {
  Object.defineProperty(navigator, "geolocation", {
    configurable: true,
    value: {
      getCurrentPosition: (ok: (p: unknown) => void) =>
        ok({ coords: { latitude: 19.16, longitude: 77.31, accuracy: 1200 } }),
    },
  });
  class FakeSR {
    lang = "en-IN"; interimResults = true; continuous = true;
    onresult: ((ev: { results: ArrayLike<{ isFinal: boolean; 0: { transcript: string } }> }) => void) | null = null;
    onerror: (() => void) | null = null;
    start() { this.onresult?.({ results: [{ isFinal: true, 0: { transcript: "Pipe leaking near bus stand" } }] }); }
    stop() {}
  }
  (window as unknown as { SpeechRecognition?: unknown }).SpeechRecognition = FakeSR;

  const spy = vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d2", language: "en", description: "Pipe leaking", missing_details: [], follow_up: null, ready_to_confirm: true,
    shield: false, reply_text: "Is this right?", category_suggestion: { category_id: "C003", label: "Water Supply", confidence: 0.9, label_kind: "recommendation" },
    location: { taluka: "Loha", locality: null }, summary_en: "", sentiment: "calm", review_hint: null,
  });

  render(<Chat />);
  await userEvent.click(screen.getByRole("button", { name: "Use my location" }));
  expect(await screen.findByText(/Location unavailable or weak/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: "Speak" }));
  const box = screen.getByRole("textbox", { name: "Describe your problem…" }) as HTMLTextAreaElement;
  await waitFor(() => expect(box.value).toContain("Pipe leaking near bus stand"));

  await userEvent.type(screen.getByLabelText("Taluka"), "Loha");
  await userEvent.type(screen.getByLabelText(/Landmark/), "Main bus stand");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));

  expect(spy).toHaveBeenCalledWith(expect.objectContaining({
    text: "Pipe leaking near bus stand. Taluka: Loha, Landmark: Main bus stand",
  }));
});

test("a browser without speech recognition records, and the server listens", async () => {
  vi.spyOn(wav, "startWavRecorder").mockResolvedValue({ stop: () => new Blob(["RIFF"], { type: "audio/wav" }) } as wav.WavHandle);
  URL.createObjectURL = vi.fn(() => "blob:voice"); URL.revokeObjectURL = vi.fn();
  const audio = vi.spyOn(client.api, "draftAudio").mockResolvedValue({
    draft_id: "d9", language: "en", description: "pothole", transcript: "big pothole in Loha", missing_details: [], follow_up: null, ready_to_confirm: false,
    shield: false, reply_text: "Is that right?", category_suggestion: null, location: { taluka: null, locality: null }, summary_en: "", sentiment: "calm", review_hint: null,
  });
  render(<Chat />);
  await userEvent.click(screen.getByRole("button", { name: "Speak" }));
  await userEvent.click(await screen.findByRole("button", { name: "Stop" }));
  expect(await screen.findByText("big pothole in Loha")).toBeInTheDocument();
  expect(audio).toHaveBeenCalledWith(expect.objectContaining({ language: "en", audio: expect.any(Blob) }));
});

test("an unsure complaint type is chosen in the chat, not in the preview", async () => {
  const answer = { draft_id: "d1", language: "en" as const, description: "the street light is broken", missing_details: ["category"], follow_up: "Which one?", ready_to_confirm: false, shield: false,
    reply_text: "Which one?", category_suggestion: null, location: { taluka: "Nanded", locality: null }, summary_en: "", sentiment: "calm" as const, review_hint: null, category_options: [{ category_id: "C009", label: "Lighting / Streetlight not working" }] };
  const spy = vi.spyOn(client.api, "draft").mockResolvedValue(answer);
  render(<><LangPicker /><Chat /></>);
  await userEvent.click(screen.getByRole("button", { name: "English" }));
  await userEvent.type(screen.getByRole("textbox"), "the street light is broken");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  const choice = await screen.findByRole("button", { name: "Lighting / Streetlight not working" });
  expect(choice.closest("[aria-live]")).not.toBeNull();
  expect(screen.getAllByRole("button", { name: "Lighting / Streetlight not working" })).toHaveLength(1);
  await userEvent.click(choice);
  expect(spy).toHaveBeenLastCalledWith(expect.objectContaining({ text: "C009" }));
});
