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

test("DraftCard renders searchable taluka chips and submit-anyway option", async () => {
  const { default: userEvent } = await import("@testing-library/user-event");
  const { vi } = await import("vitest");
  const onPick = vi.fn();
  const onUnverified = vi.fn();
  render(
    <DraftCard
      draft={{
        ...base,
        out_of_jurisdiction: true,
        allow_unverified_location: true,
        taluka_options: [{ id: "Loha", label: "Loha" }, { id: "Nanded", label: "Nanded" }],
      }}
      lang="en"
      onConfirm={() => {}}
      onPickTaluka={onPick}
      onSubmitUnverified={onUnverified}
      busy={false}
    />,
  );
  await userEvent.type(screen.getByPlaceholderText(/search taluka/i), "Loh");
  expect(screen.queryByRole("button", { name: "Nanded" })).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Loha" }));
  expect(onPick).toHaveBeenCalledWith("Loha");
  await userEvent.click(screen.getByRole("button", { name: /not listed/i }));
  expect(onUnverified).toHaveBeenCalled();
});

test("DraftCard localises missing fields, urgency, and category chips in Hindi and Marathi", () => {
  render(
    <DraftCard
      draft={{
        ...base,
        language: "hi",
        urgency: "high",
        missing_details: ["category", "taluka"],
        category_options: [{ category_id: "C001", label: "सड़कें / गड्ढे" }],
      }}
      lang="hi"
      onConfirm={() => {}}
      busy={false}
    />,
  );
  expect(screen.getByText("उच्च")).toBeInTheDocument();
  expect(screen.getByText("श्रेणी, तालुका")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "सड़कें / गड्ढे" })).toBeInTheDocument();

  render(
    <DraftCard
      draft={{
        ...base,
        language: "mr",
        urgency: "critical",
        missing_details: ["description"],
        category_options: [{ category_id: "C001", label: "रस्ते / खड्डे" }],
      }}
      lang="mr"
      onConfirm={() => {}}
      busy={false}
    />,
  );
  expect(screen.getByText("अत्यंत तातडीचे")).toBeInTheDocument();
  expect(screen.getByText("तपशील")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "रस्ते / खड्डे" })).toBeInTheDocument();
});
