import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { LangPicker } from "../../components/LangPicker";
import { MissedCall } from "./MissedCall";

beforeEach(() => {
  sessionStorage.clear();
  vi.stubEnv("VITE_USE_SIMULATED_CALL", "true");
});
afterEach(() => {
  vi.unstubAllEnvs();
  vi.restoreAllMocks();
});

const turn = (over: Partial<client.CallTurn>): client.CallTurn => ({
  session_id: "IVR-1", submitted: false, ready_to_confirm: false, reply_text: "", reply_audio_b64: null, ...over,
});

test("a missed call leads to a registered complaint and a spoken status", async () => {
  vi.spyOn(client.api, "missedCall").mockResolvedValue({ session_id: "IVR-1", status: "callback_queued", language: "en", prompt: "Please speak", prompt_audio_b64: null });
  const say = vi.spyOn(client.api, "callTurn")
    .mockResolvedValueOnce(turn({ reply_text: "Pothole in Loha. Shall I submit?", ready_to_confirm: true, transcript: "Pothole in Loha" }))
    .mockResolvedValueOnce(turn({ submitted: true, grievance_id: "NS-000009", grievance_status: "ASSIGNED", case_token: "code-9", reply_text: "Registered" }));
  vi.spyOn(client.api, "callStatus").mockResolvedValue({ grievance_id: "NS-000009", grievance_status: "ASSIGNED", status_text: "NS-000009 is assigned", status_audio_b64: null });

  render(<><LangPicker /><MissedCall /></>);
  await userEvent.type(screen.getByLabelText("Your phone number"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Give a missed call" }));
  expect(client.api.missedCall).toHaveBeenCalledWith("9876543210", "en");
  expect(await screen.findByText("Please speak")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /confirm and submit/i })).not.toBeInTheDocument();

  await userEvent.type(screen.getByLabelText("Type instead of speaking"), "Pothole in Loha");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(say).toHaveBeenLastCalledWith("IVR-1", { text: "Pothole in Loha", language: "en" });
  await userEvent.click(await screen.findByRole("button", { name: /confirm and submit/i }));
  expect(say).toHaveBeenLastCalledWith("IVR-1", { confirm: true, language: "en" });

  expect(await screen.findByText("NS-000009")).toBeInTheDocument();
  expect(screen.getByText("code-9")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Hear the status" }));
  expect(await screen.findByText("NS-000009 is assigned")).toBeInTheDocument();
});

test("a wrong number is explained in the chosen language", async () => {
  vi.spyOn(client.api, "missedCall").mockRejectedValue(new client.ApiError(422, [{ msg: "bad phone" }]));
  render(<><LangPicker /><MissedCall /></>);
  await userEvent.click(screen.getByRole("button", { name: "मराठी" }));
  await userEvent.type(screen.getByLabelText("तुमचा फोन नंबर"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "मिस्ड कॉल द्या" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("१० अंकी");
});

test("changing the language during a call repeats the message, text and audio, in that language", async () => {
  vi.spyOn(client.api, "missedCall").mockResolvedValue({ session_id: "IVR-1", status: "callback_queued", language: "en", prompt: "Please speak", prompt_audio_b64: "RU4=" });
  const change = vi.spyOn(client.api, "callLanguage").mockResolvedValue({ session_id: "IVR-1", language: "hi", prompt: "कृपया बोलें", prompt_audio_b64: "SEk=" });
  const { container } = render(<><LangPicker /><MissedCall /></>);
  await userEvent.type(screen.getByLabelText("Your phone number"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Give a missed call" }));
  await screen.findByText("Please speak");
  expect(change).not.toHaveBeenCalled();
  const before = container.querySelector("audio");

  await userEvent.click(screen.getByRole("button", { name: "हिंदी" }));
  expect(await screen.findByText("कृपया बोलें")).toBeInTheDocument();
  expect(change).toHaveBeenCalledExactlyOnceWith("IVR-1", "hi", expect.any(Array));
  expect(screen.queryByText("Please speak")).not.toBeInTheDocument();
  const after = container.querySelectorAll("audio");
  expect(after).toHaveLength(1);
  expect(after[0].getAttribute("src")).toContain("SEk=");
  expect(after[0]).not.toBe(before); // a new player, so it plays by itself
});

test("if the language change fails, the call goes on and it is not retried in a loop", async () => {
  vi.spyOn(client.api, "missedCall").mockResolvedValue({ session_id: "IVR-1", status: "callback_queued", language: "en", prompt: "Please speak", prompt_audio_b64: null });
  const change = vi.spyOn(client.api, "callLanguage").mockRejectedValue(new Error("down"));
  render(<><LangPicker /><MissedCall /></>);
  await userEvent.type(screen.getByLabelText("Your phone number"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Give a missed call" }));
  await screen.findByText("Please speak");
  await userEvent.click(screen.getByRole("button", { name: "हिंदी" }));
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(change).toHaveBeenCalledTimes(1);
  expect(screen.getByText("Please speak")).toBeInTheDocument();
});

const callUpTo = async (first: Partial<client.CallTurn>) => {
  vi.spyOn(client.api, "missedCall").mockResolvedValue({ session_id: "IVR-1", status: "callback_queued", language: "en", prompt: "Please speak", prompt_audio_b64: null });
  const say = vi.spyOn(client.api, "callTurn").mockResolvedValueOnce(turn(first));
  render(<><LangPicker /><MissedCall /></>);
  await userEvent.type(screen.getByLabelText("Your phone number"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Give a missed call" }));
  await userEvent.type(await screen.findByLabelText("Type instead of speaking"), "Big potholes");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  return say;
};

test("the call shows the places to choose from, by district, and choosing one answers the question", async () => {
  const say = await callUpTo({
    reply_text: "Which taluka?",
    taluka_options: [
      { id: "Loha", label: "Loha", group: "Nanded district", also: "" },
      { id: "Mumbai City", label: "Mumbai City", group: "Mumbai City", also: "Bombay" },
      { id: "Andheri", label: "Andheri", group: "Mumbai Suburban", also: "" },
    ],
  });
  say.mockResolvedValueOnce(turn({ reply_text: "Noted for Mumbai City", ready_to_confirm: true, taluka_options: [] }));
  await userEvent.type(await screen.findByRole("searchbox"), "bombay");
  expect(screen.queryByRole("button", { name: "Loha" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Mumbai City" }));
  expect(say).toHaveBeenLastCalledWith("IVR-1", { text: "Mumbai City", language: "en" });
  expect(await screen.findByRole("button", { name: /confirm and submit/i })).toBeInTheDocument();
  expect(screen.queryByRole("searchbox")).not.toBeInTheDocument();
});

test("a complaint can be submitted on the call when the place is not in the list", async () => {
  const say = await callUpTo({
    reply_text: "I do not know that place", allow_unverified_location: true,
    taluka_options: [{ id: "Loha", label: "Loha", group: "Nanded district", also: "" }],
  });
  say.mockResolvedValueOnce(turn({ submitted: true, grievance_id: "NS-000010", grievance_status: "HUMAN_REVIEW", reply_text: "Registered" }));
  await userEvent.click(await screen.findByRole("button", { name: /not listed/i }));
  expect(say).toHaveBeenLastCalledWith("IVR-1", { confirm: true, not_listed: true, language: "en" });
  expect(await screen.findByText("NS-000010")).toBeInTheDocument();
});

test("the call shows the complaint types when it asks for one", async () => {
  const say = await callUpTo({ reply_text: "Which one?", category_options: [{ category_id: "C001", label: "Roads / Potholes" }] });
  say.mockResolvedValueOnce(turn({ reply_text: "ok" }));
  await userEvent.click(await screen.findByRole("button", { name: "Roads / Potholes" }));
  expect(say).toHaveBeenLastCalledWith("IVR-1", { text: "C001", language: "en" });
});

test("a case that was read out is answered with a tap", async () => {
  vi.spyOn(client.api, "missedCall").mockResolvedValue({ session_id: "IVR-1", status: "callback_queued", language: "en", prompt: "Please speak", prompt_audio_b64: null });
  const say = vi.spyOn(client.api, "callTurn")
    .mockResolvedValueOnce(turn({ reply_text: "Is it this one?", same: { kind: "area", grievance_id: "NS-000001", people: 12 } }))
    .mockResolvedValueOnce(turn({ submitted: true, grievance_id: "NS-000001", grievance_status: "ASSIGNED", people: 13, reply_text: "You follow it" }));
  render(<><LangPicker /><MissedCall /></>);
  await userEvent.type(screen.getByLabelText("Your phone number"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Give a missed call" }));
  await userEvent.type(await screen.findByLabelText("Type instead of speaking"), "Pothole in Loha{Enter}");
  expect(await screen.findByText("12 people reported this")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Same problem, join" }));
  expect(say).toHaveBeenLastCalledWith("IVR-1", { text: "same", language: "en" });
  expect(await screen.findByText("13 people reported this")).toBeInTheDocument();
});
