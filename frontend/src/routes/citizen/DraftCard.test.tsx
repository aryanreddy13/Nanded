import { render, screen } from "@testing-library/react";
import { CategoryAnswer } from "../../components/Choices";
import { DraftCard } from "./DraftCard";
import type { Draft } from "../../api/client";

const base: Draft = {
  draft_id: "d1", language: "en", description: "Pothole near bus stand", missing_details: ["taluka"],
  follow_up: "Which taluka?", ready_to_confirm: false, shield: false, reply_text: "Which taluka?",
  category_suggestion: { category_id: "C001", label: "Roads / Potholes", confidence: 0.9, label_kind: "recommendation" },
  location: { taluka: null, locality: null }, summary_en: "", sentiment: "calm", review_hint: null,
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
  expect(onPick).toHaveBeenCalledWith("Loha", "Loha");
  await userEvent.click(screen.getByRole("button", { name: /not listed/i }));
  expect(onUnverified).toHaveBeenCalled();
});

test("DraftCard localises missing fields and leaves the choice of a category to the chat", () => {
  for (const [lang, fields, label, text] of [["hi", ["category", "taluka"], "सड़कें / गड्ढे", "श्रेणी, तालुका"], ["mr", ["description"], "रस्ते / खड्डे", "तपशील"]] as const) {
    const options = [{ category_id: "C001", label }];
    render(<DraftCard draft={{ ...base, language: lang, missing_details: [...fields], category_options: options }} lang={lang} onConfirm={() => {}} busy={false} />);
    expect(screen.getByText(text)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: label })).toBeNull();
    render(<CategoryAnswer busy={false} options={options} onAnswer={() => {}} />);
    expect(screen.getByRole("button", { name: label })).toBeInTheDocument();
  }
});

test("the choices render Hindi and Marathi health-family chips with no Latin-script category text", async () => {
  // @ts-expect-error vitest runs in Node with fs/path available
  const fs = await import("node:fs");
  // @ts-expect-error vitest runs in Node with fs/path available
  const path = await import("node:path");
  const yamlText: string = fs.readFileSync(
    path.resolve("../config/district/i18n_catalog.yaml"),
    "utf-8",
  );
  const getCatLabel = (cid: string, lang: "hi" | "mr") => {
    const blockMatch = yamlText.match(new RegExp(`^\\s{2}${cid}:\\s*\\r?\\n((?:\\s{4}.*\\r?\\n?)*)`, "m"));
    if (!blockMatch) throw new Error(`Missing ${cid} in i18n_catalog.yaml`);
    const langMatch = blockMatch[1].match(new RegExp(`^\\s{4}${lang}:\\s*(.+)$`, "m"));
    if (!langMatch) throw new Error(`Missing ${cid}.${lang} in i18n_catalog.yaml`);
    return langMatch[1].trim();
  };

  const healthIds = ["C011", "C012", "C030"];
  for (const lang of ["hi", "mr"] as const) {
    const opts = healthIds.map((cid) => ({ category_id: cid, label: getCatLabel(cid, lang) }));
    const { unmount } = render(
      <CategoryAnswer busy={false} options={opts} onAnswer={() => {}} />,
    );
    for (const opt of opts) {
      const btn = screen.getByRole("button", { name: opt.label });
      expect(btn).toBeInTheDocument();
      expect(btn.textContent).not.toMatch(/[A-Za-z]/);
    }
    unmount();
  }
});
