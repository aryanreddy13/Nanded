import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, vi } from "vitest";
import * as client from "../../api/client";
import { Track } from "./Track";

const base: client.GrievanceDetail = {
  grievance_id: "NS-000002", status: "ASSIGNED", category_id: "C001", department_id: "D001", officer_id: "D001", taluka: "Loha", description: "", summary_en: null, priority: null, priority_score: null, sensitive: false,
  submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-05T10:00:00Z", history: [], department_name: { en: "Public Works", hi: "लोक निर्माण", mr: "सार्वजनिक बांधकाम" },
  handover: { waiting: true, assigned_at: "2026-12-01T10:00:00Z", accepted_at: null, supervisor_decides: false },
};
afterEach(() => vi.restoreAllMocks());
async function open(g: client.GrievanceDetail) {
  vi.spyOn(client.api, "grievance").mockResolvedValue(g);
  render(<Track />);
  await userEvent.type(screen.getByPlaceholderText("NS-000001"), "NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Track" }));
  await screen.findByText("NS-000002");
}

test("the citizen reads that the department still has to accept the complaint", async () => {
  await open(base);
  expect(screen.getByText(/Sent to Public Works/)).toBeInTheDocument();
});

test("the citizen reads who accepted it, and that the supervisor chooses when nobody clearly owns it", async () => {
  await open({ ...base, status: "IN_PROGRESS", handover: { ...base.handover!, waiting: false, accepted_at: "2026-12-02T10:00:00Z" } });
  expect(screen.getByText(/Accepted by Public Works, 2 December 2026/)).toBeInTheDocument();
});

test("while the supervisor chooses, no department is named as the owner", async () => {
  await open({ ...base, status: "HUMAN_REVIEW", department_id: null, department_name: null, handover: { ...base.handover!, waiting: false } });
  expect(screen.getByText("The supervisor is choosing the right department.")).toBeInTheDocument();
});

test("the citizen answers the department's question with the phone number of the complaint", async () => {
  const answer = vi.spyOn(client.api, "answerDepartment").mockResolvedValue({ answered: true });
  await open({ ...base, asked_by_department: [{ id: 4, question: "Which bridge is it?", asked_at: "2026-12-01T12:00:00Z", answered: false }] });
  await userEvent.type(screen.getByLabelText("Your answer"), "The one near the school");
  await userEvent.type(screen.getByLabelText(/phone/i), "9876543210");
  await userEvent.click(screen.getByRole("button", { name: "Send the answer" }));
  expect(answer).toHaveBeenCalledWith("NS-000002", 4, { phone: "9876543210", answer: "The one near the school" });
  expect(await screen.findByRole("status")).toHaveTextContent("your answer was sent");
});
