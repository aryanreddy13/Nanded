import { fireEvent, screen } from "@testing-library/react-native";
import Call from "../src/app/call";
import { ApiError, api } from "../src/lib/api";
import { play } from "../src/lib/audio";
import { show } from "./helpers";

afterEach(() => jest.restoreAllMocks());

async function ring() {
  await fireEvent.changeText(await screen.findByLabelText("Your phone number"), "9876543210");
  await fireEvent.press(screen.getByRole("button", { name: "Give a missed call" }));
}

test("a call is answered, confirmed and its status heard", async () => {
  jest.spyOn(api, "missedCall").mockResolvedValue({ session_id: "s1", prompt: "What is the problem?", prompt_audio_b64: "QUJD" });
  const turn = jest.spyOn(api, "callTurn")
    .mockResolvedValueOnce({ submitted: false, ready_to_confirm: true, reply_text: "Shall I send it?", reply_audio_b64: null })
    .mockResolvedValueOnce({ submitted: true, reply_text: "Registered.", reply_audio_b64: null, grievance_id: "NS-000011" });
  jest.spyOn(api, "callStatus").mockResolvedValue({ status_text: "It is with an officer.", status_audio_b64: null });
  await show(<Call />);
  await ring();
  expect(await screen.findByText("What is the problem?")).toBeOnTheScreen();
  expect(play).toHaveBeenCalledWith({ b64: "QUJD" });
  await fireEvent.changeText(screen.getByLabelText("Type instead of speaking"), "pothole in Loha");
  await fireEvent.press(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("pothole in Loha")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Confirm and submit" }));
  expect(await screen.findByText("NS-000011")).toBeOnTheScreen();
  expect(turn).toHaveBeenLastCalledWith("s1", "en", { confirm: true });
  await fireEvent.press(screen.getByRole("button", { name: "Hear the status" }));
  expect(await screen.findByText("It is with an officer.")).toBeOnTheScreen();
});

test("changing the language repeats the question in it", async () => {
  jest.spyOn(api, "missedCall").mockResolvedValue({ session_id: "s1", prompt: "What is the problem?", prompt_audio_b64: null });
  const change = jest.spyOn(api, "callLanguage").mockResolvedValue({ session_id: "s1", prompt: "समस्या क्या है?", prompt_audio_b64: null });
  await show(<Call />);
  await ring();
  await screen.findByText("What is the problem?");
  await fireEvent.press(screen.getByRole("button", { name: "हिंदी" }));
  expect(await screen.findByText("समस्या क्या है?")).toBeOnTheScreen();
  expect(screen.queryByText("What is the problem?")).toBeNull();
  expect(change).toHaveBeenCalledWith("s1", "hi", ["welcome"]);
});

test("a wrong number is explained", async () => {
  jest.spyOn(api, "missedCall").mockRejectedValue(new ApiError(422, []));
  await show(<Call />);
  await ring();
  expect(await screen.findByRole("alert")).toHaveTextContent("Enter a 10-digit Indian mobile number.");
});
