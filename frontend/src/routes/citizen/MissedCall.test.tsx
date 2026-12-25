import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { MissedCall } from "./MissedCall";

beforeEach(() => sessionStorage.clear());
afterEach(() => vi.restoreAllMocks());

const turn = (over: Partial<client.CallTurn>): client.CallTurn => ({
  session_id: "IVR-1", submitted: false, ready_to_confirm: false, reply_text: "", reply_audio_b64: null, ...over,
});

test("a missed call leads to a registered complaint and a spoken status", async () => {
  vi.spyOn(client.api, "missedCall").mockResolvedValue({ session_id: "IVR-1", status: "callback_queued", language: "en", prompt: "Please speak", prompt_audio_b64: null });
  const say = vi.spyOn(client.api, "callTurn")
    .mockResolvedValueOnce(turn({ reply_text: "Pothole in Loha. Shall I submit?", ready_to_confirm: true, transcript: "Pothole in Loha" }))
    .mockResolvedValueOnce(turn({ submitted: true, grievance_id: "NS-000009", grievance_status: "ASSIGNED", case_token: "code-9", reply_text: "Registered" }));
  vi.spyOn(client.api, "callStatus").mockResolvedValue({ grievance_id: "NS-000009", grievance_status: "ASSIGNED", status_text: "NS-000009 is assigned", status_audio_b64: null });

  render(<MissedCall />);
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
  render(<MissedCall />);
  await userEvent.click(screen.getByRole("button", { name: "मराठी" }));
  await userEvent.type(screen.getByLabelText("तुमचा फोन नंबर"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "मिस्ड कॉल द्या" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("१० अंकी");
});
