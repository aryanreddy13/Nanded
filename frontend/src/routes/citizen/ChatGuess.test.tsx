import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { Chat } from "./Chat";

const reply = (over: Partial<client.Draft>): client.Draft => ({
  draft_id: "d1", language: "en", description: "standing outside my building", missing_details: ["category", "taluka"], follow_up: "?",
  ready_to_confirm: false, shield: false, reply_text: "Is your complaint about this: Potholes?", category_suggestion: null,
  location: { taluka: null, locality: null }, summary_en: "", sentiment: "calm", review_hint: null,
  category_guess: { category_id: "C001", label: "Potholes" }, ...over,
});

beforeEach(() => { sessionStorage.clear(); localStorage.clear(); vi.spyOn(client.api, "health").mockRejectedValue(new Error("off")); });
afterEach(() => vi.restoreAllMocks());

test.each([["Yes, that is right", "C001"], ["No, something else", "no"]])("the citizen answers the assistant's guess with %s", async (label, sent) => {
  const draft = vi.spyOn(client.api, "draft").mockResolvedValueOnce(reply({})).mockResolvedValueOnce(reply({ reply_text: "Which taluka?", category_guess: null }));
  render(<Chat />);
  await userEvent.type(screen.getByRole("textbox", { name: "Describe your problem…" }), "standing outside my building{Enter}");
  await userEvent.click(await screen.findByRole("button", { name: label }));
  expect(draft).toHaveBeenLastCalledWith(expect.objectContaining({ text: sent, draft_id: "d1" }));
  expect(await screen.findByText("Which taluka?")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: label })).not.toBeInTheDocument();
});
