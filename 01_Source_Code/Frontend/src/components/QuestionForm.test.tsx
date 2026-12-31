import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import type { Question } from "../api/client";
import { QuestionForm } from "./QuestionForm";

const all = (en: string) => ({ en, hi: `${en} hi`, mr: `${en} mr` });
const questions: Question[] = [
  { id: "landmark", type: "text", low: null, high: null, prompt: all("Nearest landmark"), options: [] },
  { id: "days", type: "integer", low: 1, high: 30, prompt: all("Days"), options: [] },
  { id: "blocked", type: "boolean", low: null, high: null, prompt: all("Is it blocked?"), options: [] },
  { id: "impact", type: "enum", low: null, high: null, prompt: all("How far?"), options: [{ value: "single", label: all("One place") }, { value: "street", label: all("Whole street") }] },
];

test("draws whatever the server asks and sends typed answers", async () => {
  const onSave = vi.fn();
  render(<QuestionForm questions={questions} lang="en" busy={false} onSave={onSave} />);
  const save = screen.getByRole("button", { name: "Save answers" });
  await userEvent.type(screen.getByLabelText("Nearest landmark"), " Bus stand ");
  await userEvent.type(screen.getByLabelText(/Days/), "31");
  await userEvent.click(screen.getByLabelText("No"));
  await userEvent.click(screen.getByLabelText("Whole street"));
  expect(save).toBeDisabled(); // 31 is too many
  await userEvent.clear(screen.getByLabelText(/Days/));
  await userEvent.type(screen.getByLabelText(/Days/), "3");
  await userEvent.click(save);
  expect(onSave).toHaveBeenCalledWith({ landmark: "Bus stand", days: 3, blocked: false, impact: "street" });
});

test("asks in the citizen's language", () => {
  render(<QuestionForm questions={questions} lang="mr" busy={false} onSave={() => {}} />);
  expect(screen.getByText("Is it blocked? mr")).toBeInTheDocument();
});
