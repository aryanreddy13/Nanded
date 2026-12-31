import { fireEvent, screen } from "@testing-library/react-native";
import Register from "../src/app/register";
import { api, type Scheme } from "../src/lib/api";
import { draft, show } from "./helpers";

const all = (s: string) => ({ en: s, hi: s, mr: s });
const scheme: Scheme = { id: "disaster_relief", label_kind: "recommendation", name: all("Natural disaster relief"), benefit: all("Money for a damaged house."),
  questions: [{ id: "natural_cause", type: "boolean", low: null, high: null, prompt: all("Was it a natural disaster?"), options: [] }] };

beforeEach(() => {
  jest.spyOn(api, "draft").mockResolvedValue(draft({ ready_to_confirm: true }));
  jest.spyOn(api, "same").mockResolvedValue({ match: null, emergency_banner: null });
  jest.spyOn(api, "submit").mockResolvedValue({ grievance_id: "NS-000020", status: "SUBMITTED", case_token: "CODE-1" });
  jest.spyOn(api, "scheme").mockResolvedValue({ scheme });
});
afterEach(() => jest.restoreAllMocks());

async function submitted() {
  await show(<Register />);
  await fireEvent.changeText(await screen.findByPlaceholderText(/./), "Flood");
  await fireEvent.press(screen.getByRole("button", { name: "Send" }));
  await fireEvent.press(await screen.findByRole("button", { name: "Confirm and submit" }));
  expect(await screen.findByText("CODE-1")).toBeOnTheScreen();
}

test("after submitting: a scheme, its questions, the final answer, and back", async () => {
  const check = jest.spyOn(api, "schemeCheck").mockResolvedValue({ result: "likely", reasons: [], tips: [], documents: [all("Aadhaar card")], apply: all("Tell your Talathi."), link: "https://nanded.gov.in/", phone: null });
  await submitted();
  await fireEvent.press(await screen.findByRole("button", { name: "Tell me more" }));
  expect(screen.queryByText("CODE-1")).toBeNull();
  await fireEvent.press(screen.getByRole("radio", { name: "Yes" }));
  await fireEvent.press(screen.getByRole("button", { name: "See the answer" }));
  expect(check).toHaveBeenCalledWith(expect.objectContaining({ draft_id: "d1", scheme_id: "disaster_relief", answers: { natural_cause: true } }));
  expect(await screen.findByText("You are likely to qualify")).toBeOnTheScreen();
  expect(screen.getByText("Tell your Talathi.")).toBeOnTheScreen();
  await fireEvent.press(screen.getByRole("button", { name: "Back to my complaint" }));
  expect(screen.getByText("CODE-1")).toBeOnTheScreen();
});

test("Not interested goes back to the submitted complaint", async () => {
  await submitted();
  await fireEvent.press(await screen.findByRole("button", { name: "Tell me more" }));
  await fireEvent.press(screen.getByRole("button", { name: "Not interested" }));
  expect(screen.getByText("CODE-1")).toBeOnTheScreen();
  expect(screen.queryByText("Natural disaster relief")).toBeNull();
});
