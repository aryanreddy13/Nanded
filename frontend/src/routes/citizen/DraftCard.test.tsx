import { render, screen } from "@testing-library/react";
import { DraftCard } from "./DraftCard";
import type { Draft } from "../../api/client";

const base: Draft = {
  draft_id: "d1", language: "en", description: "Pothole near bus stand", missing_details: ["taluka"],
  follow_up: "Which taluka?", ready_to_confirm: false, shield: false, reply_text: "Which taluka?",
  category_suggestion: { category_id: "C001", label: "Roads / Potholes", confidence: 0.9, label_kind: "recommendation" },
  location: { taluka: null, locality: null }, urgency: "medium", summary_en: "", sentiment: "calm", review_hint: null,
};

test("DraftCard disables confirm when not ready", () => {
  render(<DraftCard draft={base} lang="en" onConfirm={() => {}} busy={false} />);
  expect(screen.getByRole("button", { name: /confirm/i })).toBeDisabled();
  expect(screen.getByText(/recommendation/i)).toBeInTheDocument();
});

test("DraftCard enables confirm when ready", () => {
  render(<DraftCard draft={{ ...base, ready_to_confirm: true, missing_details: [] }} lang="en" onConfirm={() => {}} busy={false} />);
  expect(screen.getByRole("button", { name: /confirm/i })).toBeEnabled();
});
