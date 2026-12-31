import { fireEvent, screen } from "@testing-library/react-native";
import { router } from "expo-router";
import SevakScreen from "../src/app/sevak";
import { api } from "../src/lib/api";
import { consumeCarriedText } from "../src/lib/carry";
import { show } from "./helpers";

jest.mock("expo-router", () => ({ router: { navigate: jest.fn() } }));

afterEach(() => { jest.restoreAllMocks(); jest.clearAllMocks(); });

test("Sevak asks question, carries complaint text to Register, masks sensitive token, and shows SOS on danger", async () => {
  const spy = jest.spyOn(api, "sevakChat")
    .mockResolvedValueOnce({
      reply: "Categories use demo data. Water supply SLA is 3 days.", language: "en", intent: "catalog",
      actions: [], needs_token: false, token_invalid: false, status_restricted: false,
      emergency: false, fallback: false, demo_data: true,
    })
    .mockResolvedValueOnce({
      reply: "Confidential case. Enter token below.", language: "en", intent: "status",
      actions: [], grievance_id: "NS-000002", needs_token: true, token_invalid: false, status_restricted: false,
      emergency: false, fallback: false, demo_data: true,
    })
    .mockResolvedValueOnce({
      reply: "I can carry this to Register for you.", language: "en", intent: "complaint",
      actions: ["register"], carry_text: "Open drain on main road",
      needs_token: false, token_invalid: false, status_restricted: false,
      emergency: false, fallback: false, demo_data: true,
    })
    .mockResolvedValueOnce({
      reply: "Call 108/112 or hold SOS.", language: "en", intent: "emergency",
      actions: ["sos", "call_108", "call_112"], needs_token: false, token_invalid: false, status_restricted: false,
      emergency: true, fallback: false, demo_data: true,
    });

  await show(<SevakScreen />);
  const input = screen.getByLabelText("Ask Sevak (typed chat only)…");
  await fireEvent.changeText(input, "How do I use this app?");
  await fireEvent.press(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByText(/Water supply SLA is 3 days/)).toBeOnTheScreen();
  await fireEvent.changeText(input, "Status NS-000002");
  await fireEvent.press(screen.getByRole("button", { name: "Ask" }));
  const tok = await screen.findByLabelText("Private case token (masked)");
  expect(tok.props.secureTextEntry).toBe(true);

  await fireEvent.changeText(input, "Open drain on main road");
  await fireEvent.press(screen.getByRole("button", { name: "Ask" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Carry to Register" }));
  expect(consumeCarriedText()).toBe("Open drain on main road");
  expect(router.navigate).toHaveBeenCalledWith("/register");

  await fireEvent.changeText(input, "chest pain");
  await fireEvent.press(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByRole("button", { name: "Call 108 for an ambulance" })).toBeOnTheScreen();
  expect(spy).toHaveBeenCalledTimes(4);
});
