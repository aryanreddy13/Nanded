import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import App from "./App";
import * as client from "./api/client";

beforeEach(() => {
  sessionStorage.clear();
  window.history.pushState({}, "", "/");
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
});
afterEach(() => vi.restoreAllMocks());

test("the opening screen explains the steps and gives way to the conversation", async () => {
  vi.spyOn(client.api, "draft").mockResolvedValue({
    draft_id: "d1", language: "en", description: "Pothole", missing_details: ["taluka"], follow_up: null, ready_to_confirm: false,
    shield: false, reply_text: "Which taluka?", category_suggestion: null, location: { taluka: null, locality: null },
    summary_en: "", sentiment: "neutral", review_hint: null,
  });
  render(<App />);
  expect(screen.getByText("You decide if it is fixed")).toBeInTheDocument();
  await userEvent.type(screen.getByRole("textbox", { name: "Describe your problem…" }), "Pothole");
  await userEvent.click(screen.getByRole("button", { name: "Send" }));
  expect(await screen.findByText("Which taluka?")).toBeInTheDocument();
  expect(screen.queryByText("You decide if it is fixed")).not.toBeInTheDocument();
});

test("the menu marks the current page and follows the chosen language", async () => {
  render(<App />);
  const links = () => screen.getAllByRole("link", { current: "page" });
  expect(links()[0]).toHaveTextContent("Register");
  await userEvent.click(screen.getByRole("button", { name: "मराठी" }));
  expect(links()[0]).toHaveTextContent("तक्रार नोंदवा");
});
