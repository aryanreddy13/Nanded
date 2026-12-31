import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import { api, type Draft, type Scheme, type SchemeAnswer } from "../../api/client";
import { LangPicker } from "../../components/LangPicker";
import { Chat } from "./Chat";

const all = (s: string) => ({ en: s, hi: s, mr: s });
const scheme: Scheme = { id: "disaster_relief", label_kind: "recommendation", name: all("Natural disaster relief"), benefit: all("Money for a damaged house."),
  questions: [{ id: "natural_cause", type: "boolean", low: null, high: null, prompt: all("Was it a natural disaster?"), options: [] }] };
const answer: SchemeAnswer = { result: "likely", reasons: [], tips: [all("Ask for the panchnama first.")], documents: [all("Aadhaar card")], apply: all("Tell your Talathi."), link: "https://nanded.gov.in/", phone: null };
const draft: Draft = { draft_id: "d1", language: "en", description: "Flood", missing_details: [], follow_up: null, ready_to_confirm: true, shield: false, reply_text: "Is this right?",
  category_suggestion: { category_id: "C027", label: "Flooding", confidence: 0.9, label_kind: "recommendation" }, location: { taluka: "Loha", locality: null }, summary_en: "", sentiment: "calm", review_hint: null };

beforeEach(() => {
  sessionStorage.clear(); localStorage.clear(); localStorage.setItem("nyaya.lang", "en");
  vi.spyOn(api, "draft").mockResolvedValue(draft);
  vi.spyOn(api, "same").mockResolvedValue({ match: null, emergency_banner: null });
  vi.spyOn(api, "submit").mockResolvedValue({ grievance_id: "NS-000020", status: "SUBMITTED", case_token: "CODE-1" });
});
afterEach(() => vi.restoreAllMocks());

async function submitted() {
  render(<><LangPicker /><Chat /></>);
  await userEvent.click(screen.getByRole("button", { name: "English" }));
  await userEvent.type(screen.getByRole("textbox"), "Flood");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  await userEvent.click(await screen.findByRole("button", { name: "Confirm and submit" }));
  expect(await screen.findByText("NS-000020")).toBeVisible();
}

test("after submitting: a scheme, its questions, the final answer, and back to the complaint", async () => {
  vi.spyOn(api, "scheme").mockResolvedValue({ scheme });
  const check = vi.spyOn(api, "schemeCheck").mockResolvedValue(answer);
  await submitted();
  expect(await screen.findByText("Natural disaster relief")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Tell me more" }));
  expect(screen.getByText("CODE-1")).not.toBeVisible();
  await userEvent.click(screen.getByRole("radio", { name: "Yes" }));
  await userEvent.click(screen.getByRole("button", { name: "See the answer" }));
  expect(check).toHaveBeenCalledWith(expect.objectContaining({ draft_id: "d1", scheme_id: "disaster_relief", answers: { natural_cause: true } }));
  expect(await screen.findByText("You are likely to qualify")).toBeVisible();
  expect(screen.getByText("Tell your Talathi.")).toBeVisible();
  expect(screen.getByText("Ask for the panchnama first.")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "Back to my complaint" }));
  expect(screen.getByText("CODE-1")).toBeVisible();
});

test("Not interested goes back to the submitted complaint, also from the questions", async () => {
  vi.spyOn(api, "scheme").mockResolvedValue({ scheme });
  await submitted();
  await userEvent.click(await screen.findByRole("button", { name: "Tell me more" }));
  await userEvent.click(screen.getByRole("button", { name: "Not interested" }));
  expect(screen.getByText("CODE-1")).toBeVisible();
  expect(screen.queryByText("Natural disaster relief")).toBeNull();
});

test("no scheme, or no answer from the server: only the submitted complaint", async () => {
  vi.spyOn(api, "scheme").mockRejectedValue(new Error("offline"));
  await submitted();
  expect(screen.queryByRole("button", { name: "Tell me more" })).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
});

test("a failed check keeps the answers, so the citizen can try again", async () => {
  vi.spyOn(api, "scheme").mockResolvedValue({ scheme });
  vi.spyOn(api, "schemeCheck").mockRejectedValueOnce(new Error("offline")).mockResolvedValue({ ...answer, result: "unlikely", reasons: [all("Only for natural disasters.")] });
  await submitted();
  await userEvent.click(await screen.findByRole("button", { name: "Tell me more" }));
  await userEvent.click(screen.getByRole("radio", { name: "No" }));
  await userEvent.click(screen.getByRole("button", { name: "See the answer" }));
  expect(await screen.findByRole("alert")).toBeVisible();
  await userEvent.click(screen.getByRole("button", { name: "See the answer" }));
  expect(await screen.findByText("You probably do not qualify")).toBeVisible();
  expect(screen.getByText("Only for natural disasters.")).toBeVisible();
});
