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

test("Chat sends recording immediately without preview and renders citizen blob + lazy /api/tts player", async () => {
  Object.defineProperty(URL, "createObjectURL", { writable: true, value: vi.fn(() => "blob:mock-citizen-audio") });
  Object.defineProperty(URL, "revokeObjectURL", { writable: true, value: vi.fn() });
  vi.spyOn(HTMLMediaElement.prototype, "play").mockImplementation(() => Promise.resolve());

  const spy = vi.spyOn(client.api, "draftAudio").mockResolvedValue({
    draft_id: "d2", language: "mr", description: "pothole", missing_details: ["taluka"], follow_up: "?", ready_to_confirm: false,
    shield: false, reply_text: "कोणता तालुका?", category_suggestion: null, location: { taluka: null, locality: null },
    urgency: "medium", summary_en: "", sentiment: "calm", review_hint: null, transcript: "खड्डे",
    reply_audio_url: "/api/tts?text_id=abc123",
  });
  render(<Chat />);
  const fileInput = screen.getByLabelText(/voice file/i) as HTMLInputElement;
  const file = new File(["RIFF"], "voice.wav", { type: "audio/wav" });
  await userEvent.upload(fileInput, file);

  expect(spy).toHaveBeenCalled();
  expect(await screen.findByText(/कोणता तालुका/)).toBeInTheDocument();
  const audios = Array.from(document.querySelectorAll("audio"));
  expect(audios.some((a) => a.getAttribute("src") === "blob:mock-citizen-audio")).toBe(true);
  expect(audios.some((a) => (a.getAttribute("src") || "").endsWith("/api/tts?text_id=abc123"))).toBe(true);
});

test("Chat ticket card shows department, ETA range, and opens Why card on click", async () => {
  vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d3", language: "mr", description: "लोहा रस्त्यावर मोठा खड्डा", missing_details: [],
    follow_up: null, ready_to_confirm: true, shield: false, reply_text: "पुष्टी करा.",
    category_suggestion: { category_id: "C001", label: "Potholes", confidence: 0.94, label_kind: "recommendation" },
    location: { taluka: "Loha", locality: "Loha Town" }, urgency: "high", summary_en: "Pothole in Loha",
    sentiment: "calm", review_hint: null,
  });
  vi.spyOn(client.api, "submit").mockResolvedValue({
    grievance_id: "NS-000099", status: "ASSIGNED",
    department: "Public Works Department", eta_range: ["2026-12-10", "2026-12-15"],
  });
  vi.spyOn(client.api, "why").mockResolvedValue({
    grievance_id: "NS-000099", language: "mr", department: "Public Works Department",
    routed_because: "Matched category 'Roads' -> Public Works Department (SLA 5d, taluka Loha).",
    top_precedents: [
      { id: "HIST-0001", category_id: "C001", resolution_days: 3, outcome: "CLOSED" },
      { id: "HIST-0002", category_id: "C001", resolution_days: 4, outcome: "CLOSED" },
      { id: "HIST-0003", category_id: "C001", resolution_days: 5, outcome: "CLOSED" },
    ],
    eta_range: ["2026-12-10", "2026-12-15"], label: "recommendation",
  });

  render(<Chat />);
  await userEvent.type(screen.getByRole("textbox"), "लोहा तालुक्यात मुख्य रस्त्यावर मोठा खड्डा पडला आहे");
  await userEvent.click(screen.getByRole("button", { name: /send/i }));
  await userEvent.click(await screen.findByRole("button", { name: /confirm|पुष्टी करा/i }));

  expect(await screen.findByText(/Public Works Department/)).toBeInTheDocument();
  expect(screen.getByText(/2026-12-10 to 2026-12-15/)).toBeInTheDocument();

  await userEvent.click(screen.getByRole("button", { name: /Why this routing\?/i }));
  expect(await screen.findByText(/HIST-0001/)).toBeInTheDocument();
  expect(screen.getByText(/HIST-0003/)).toBeInTheDocument();
});

test("Chat displays red 108/112 banner instantly while typing emergency Hindi chest pain", async () => {
  render(<Chat />);
  await userEvent.click(screen.getByRole("button", { name: "हिंदी" }));
  await userEvent.type(screen.getByRole("textbox"), "मुझे सीने में तेज दर्द हो रहा है");
  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent(/108/);
  expect(alert).toHaveTextContent(/112/);
});
