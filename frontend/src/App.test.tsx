import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import App from "./App";
import * as client from "./api/client";

beforeEach(() => {
  sessionStorage.clear();
  window.history.pushState({}, "", "/citizen");
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
  vi.spyOn(client.api, "categories").mockResolvedValue([]);
  vi.spyOn(client.api, "head").mockResolvedValue({ date: "2026-12-29", seq: 0, hash: "abc" });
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

test("the portal shell follows the chosen language on citizen routes", async () => {
  render(<App />);
  expect(screen.getAllByRole("link", { name: /Track Grievance/i })[0]).toHaveAttribute("href", "/track");
  await userEvent.click(screen.getAllByRole("button", { name: "मराठी" })[0]);
  expect(screen.getAllByRole("link", { name: /स्थिती पहा/i })[0]).toHaveAttribute("href", "/track");
});

test("the portal home page exposes existing citizen and officer services", async () => {
  window.history.pushState({}, "", "/");
  render(<App />);
  expect(screen.getByText("GRIEVANCE REDRESSAL PORTAL")).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: /Post Grievance/i })[0]).toHaveAttribute("href", "/citizen");
  expect(screen.getByRole("link", { name: /Track Grievances Status/i })).toHaveAttribute("href", "/track");
  expect(screen.getByRole("link", { name: /Seva Sathi Voice Call/i })).toHaveAttribute("href", "/call");
  expect(screen.getAllByRole("link", { name: /Officer Login/i })[0]).toHaveAttribute("href", "/admin");
  await userEvent.click(screen.getByRole("button", { name: /Open Sevak AI Assistant/i }));
  expect(await screen.findByRole("dialog", { name: "Sevak AI" })).toBeInTheDocument();
});

test("citizen login and verification routes render inside the portal shell", async () => {
  window.history.pushState({}, "", "/login");
  const { unmount } = render(<App />);
  expect(screen.getByRole("heading", { name: "Citizen Login" })).toBeInTheDocument();
  expect(screen.getAllByRole("link", { name: /Citizen Registration/i })[0]).toHaveAttribute("href", "/register");
  unmount();

  window.history.pushState({}, "", "/register");
  render(<App />);
  expect(screen.getByRole("heading", { name: "Verification" })).toBeInTheDocument();
  expect(screen.getByRole("radio", { name: "Indian" })).toBeChecked();
});
