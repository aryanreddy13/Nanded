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
