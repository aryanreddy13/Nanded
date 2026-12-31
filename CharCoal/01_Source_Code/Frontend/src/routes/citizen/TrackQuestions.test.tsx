import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import { api, type GrievanceDetail } from "../../api/client";
import { LangPicker } from "../../components/LangPicker";
import { Track } from "./Track";

const all = (en: string) => ({ en, hi: en, mr: en });
const found = (questions: GrievanceDetail["questions"]): GrievanceDetail => ({
  grievance_id: "NND-2026-000123", status: "ASSIGNED", category_id: "C001", department_id: "D021", officer_id: "D021-O2", taluka: "Nanded", description: "Pothole", summary_en: null,
  priority: null, priority_score: null, sensitive: false, needs_code: false, submitted_at: "2026-01-01T09:30:00Z", due_at: "2026-01-05T09:30:00Z", history: [],
  department_name: all("Road Inspection Cell"), questions,
});

afterEach(() => vi.restoreAllMocks());

test("an existing complaint is asked only for what is new", async () => {
  localStorage.setItem("nyaya.lang", "en");
  vi.spyOn(api, "grievance").mockResolvedValueOnce(found([{ id: "landmark", type: "text", low: null, high: null, prompt: all("Nearest public landmark"), options: [] }])).mockResolvedValue(found([]));
  const answer = vi.spyOn(api, "answer").mockResolvedValue({ questions: [] });
  render(<MemoryRouter><LangPicker /><Track /></MemoryRouter>);
  await userEvent.click(screen.getByRole("button", { name: "English" }));
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NND-2026-000123");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  expect(await screen.findByText(/Road Inspection Cell/)).toBeInTheDocument();
  expect(screen.getByText(/1 January 2026/)).toBeInTheDocument();
  await userEvent.type(screen.getByLabelText("Nearest public landmark"), "Bus stand");
  await userEvent.type(screen.getByLabelText("Phone number you gave"), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Save answers" }));
  expect(answer).toHaveBeenCalledWith("NND-2026-000123", { phone: "9876543210", answers: { landmark: "Bus stand" } });
  expect(await screen.findByText(/your answers were added/)).toBeInTheDocument();
  expect(screen.queryByLabelText("Nearest public landmark")).toBeNull();
});
