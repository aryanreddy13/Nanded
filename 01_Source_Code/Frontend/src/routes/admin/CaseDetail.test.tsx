import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { CaseDetail } from "./CaseDetail";

const detail: client.GrievanceDetail = {
  grievance_id: "NS-000002", status: "HUMAN_REVIEW", category_id: "C001", department_id: "D001", officer_id: null,
  taluka: "Loha", description: "Pothole near the bus stand", summary_en: null, priority: "HIGH",
  priority_score: { value: 0.5, label: "recommendation" }, sensitive: false,
  submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z", history: [],
};

beforeEach(() => {
  vi.spyOn(client.api, "casePhotos").mockResolvedValue([]);
  vi.spyOn(client.api, "closureReports").mockResolvedValue({ waiting: false, reports: [] });
  for (const k of ["taskBoard", "verification", "casePhoto", "precedents"] as const) if (k in client.api) vi.spyOn(client.api, k as "taskBoard").mockRejectedValue(new Error("none"));
  vi.spyOn(client.api, "fcaw").mockRejectedValue(new Error("none"));
  vi.spyOn(client.api, "why").mockRejectedValue(new Error("none"));
  vi.spyOn(client.api, "auditLogs").mockResolvedValue([]);
});
afterEach(() => vi.restoreAllMocks());

test("Escape closes the case, and the status is shown in words", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue(detail);
  const onClose = vi.fn();
  render(<CaseDetail id="NS-000002" onClose={onClose} />);
  expect(await screen.findByText("Pothole near the bus stand")).toBeInTheDocument();
  expect(screen.getByText("Human Review")).toBeInTheDocument();
  expect(screen.queryByText("HUMAN_REVIEW")).not.toBeInTheDocument();
  await userEvent.keyboard("{Escape}");
  expect(onClose).toHaveBeenCalled();
});

test("a case that cannot be loaded says so instead of showing nothing", async () => {
  vi.spyOn(client.api, "grievance").mockRejectedValue(new client.ApiError(404, "not found"));
  render(<CaseDetail id="NS-000002" onClose={() => {}} />);
  expect(await screen.findByRole("alert")).toHaveTextContent(/NS-000002 could not be loaded/);
});


test("the officer sees the citizen's photo", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue(detail);
  vi.spyOn(client.api, "casePhotos").mockResolvedValue([{ id: "p1", at: "2026-12-01T10:00:00Z" }]);
  const file = vi.spyOn(client.api, "casePhoto").mockResolvedValue(new Blob(["x"], { type: "image/jpeg" }));
  URL.createObjectURL = vi.fn(() => "blob:photo");
  URL.revokeObjectURL = vi.fn();
  const { unmount } = render(<CaseDetail id="NS-000002" onClose={() => {}} />);
  expect(await screen.findByRole("img", { name: "Photo 1 from the citizen" })).toHaveAttribute("src", "blob:photo");
  expect(file).toHaveBeenCalledWith("NS-000002", "p1");
  unmount();
  expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:photo");
});

test("a case without a photo says so", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue(detail);
  render(<CaseDetail id="NS-000002" onClose={() => {}} />);
  expect(await screen.findByText("No photo is stored with this complaint.")).toBeInTheDocument();
});

test("officers and supervisors see both deadlines of a reopened case", async () => {
  vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail, status: "REOPENED", submitted_at: "2026-01-01T09:30:00Z", due_at: "2026-01-06T09:30:00Z",
    deadlines: {
    original: { from: "2026-01-01T09:30:00Z", due_at: "2026-01-06T09:30:00Z", status: "missed" as const },
    rework: [{ round: 1, from: "2026-01-06T19:00:00Z", due_at: "2026-01-09T19:00:00Z", days: 3, status: "running" as const }],
  } });
  render(<CaseDetail id="NS-000002" onClose={() => {}} />);
  const box = await screen.findByRole("region", { name: "Deadlines" });
  expect(box).toHaveTextContent(/Original deadline: 6 January 2026.*Missed/);
  expect(box).toHaveTextContent(/Rework deadline: 10 January 2026.*Running/);
  expect(screen.queryByText("Due")).not.toBeInTheDocument();
});

test("an anonymous citizen's details are shown only after asking with a reason", async () => {
  const get = vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail, anonymous: true, details_requested: false });
  const ask = vi.spyOn(client.api, "requestDetails").mockResolvedValue({ details_requested: true });
  render(<CaseDetail id="NS-000002" onClose={() => {}} />);
  expect(await screen.findByText("This citizen chose to stay anonymous")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Request the details" })).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Why you need the details"), "I have to reach the house");
  get.mockResolvedValue({ ...detail, anonymous: true, details_requested: true, description: "Pothole, call Asha" });
  await userEvent.click(screen.getByRole("button", { name: "Request the details" }));
  expect(ask).toHaveBeenCalledWith("NS-000002", "I have to reach the house");
  expect(await screen.findByText("Pothole, call Asha")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Request the details" })).toBeNull();
});

const added = (id: number, text: string) => ({ id, kind: "details", reason: null, text, language: "en", at: "2026-12-30T10:00:00Z", from_follower: false, urgent: false, emergency: false, reply_by: null, late: false, answer: null, answered_at: null, photos: [] }) as unknown as client.CitizenUpdate;

test("news from the citizen appears in the open case, and a half-written answer stays", async () => {
  const load = vi.spyOn(client.api, "grievance").mockResolvedValue({ ...detail, citizen_updates: [added(1, "First words")] });
  const { rerender } = render(<CaseDetail id="NS-000002" news={0} onClose={() => {}} />);
  await userEvent.type(await screen.findByLabelText("Answer to the citizen"), "We are com");
  load.mockResolvedValue({ ...detail, citizen_updates: [added(1, "First words"), added(2, "It is deeper now")] });
  rerender(<CaseDetail id="NS-000002" news={1} onClose={() => {}} />);
  expect(await screen.findByText("It is deeper now")).toBeInTheDocument();
  expect(screen.getAllByLabelText("Answer to the citizen")[0]).toHaveValue("We are com");
  expect(client.api.casePhotos).toHaveBeenCalledTimes(2);  // they may have added a photo
  load.mockRejectedValue(new Error("offline"));
  rerender(<CaseDetail id="NS-000002" news={2} onClose={() => {}} />);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  expect(screen.getByText("It is deeper now")).toBeInTheDocument();  // what was shown is not taken away
});
