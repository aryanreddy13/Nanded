import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import * as client from "../../api/client";
import { CaseChecks } from "./CaseChecks";

afterEach(() => vi.restoreAllMocks());

const at = "2026-12-30T06:00:00Z";
const row = (kind: client.CaseCheck["kind"], state: client.CaseCheck["state"], result: Record<string, unknown> | null = null): client.CaseCheck =>
  ({ kind, state, attempts: 1, queued_at: at, started_at: at, finished_at: state === "done" || state === "failed" ? at : null, error: state === "failed" ? "RuntimeError" : null, result });
const rows = [
  row("classification", "done", { uncategorised: true, confidence: 0.6, suggestions: [{ category_id: "C001", name: "Roads / Potholes" }], keywords: ["road"] }),
  row("priority", "running"), row("location", "queued"), row("duplicates", "failed"), row("assignment", "done", { status: "HUMAN_REVIEW", department_id: null, officer_id: null }),
];

it("shows each check by itself: what is ready, what still runs and what failed", () => {
  render(<CaseChecks id="NS-000001" checks={rows} supervisor={false} onChanged={() => {}} />);
  const list = within(screen.getByRole("region", { name: "Automatic checks" }));
  expect(list.getByText("Fits no category. The AI thinks of: Roads / Potholes")).toBeInTheDocument();
  expect(list.getByText("In progress")).toBeInTheDocument();
  expect(list.getByText("Waiting")).toBeInTheDocument();
  expect(list.getByText("Failed after several attempts. The other checks go on.")).toBeInTheDocument();
  expect(list.queryByRole("button")).toBeNull();  // only a supervisor repeats a check
});

it("lets a supervisor repeat a failed check", async () => {
  const again = vi.spyOn(client.api, "retryCheck").mockResolvedValue(undefined);
  const changed = vi.fn();
  render(<CaseChecks id="NS-000001" checks={rows} supervisor onChanged={changed} />);
  fireEvent.click(screen.getByRole("button", { name: "Try again: Similar reports" }));
  await waitFor(() => expect(changed).toHaveBeenCalled());
  expect(again).toHaveBeenCalledWith("NS-000001", "duplicates");
});

it("says whether a person has answered in time", () => {
  const { rerender } = render(<CaseChecks id="x" checks={[]} first={{ due_at: at, responded_at: null, status: "missed" }} supervisor onChanged={() => {}} />);
  expect(screen.getByText(/No person had answered by 30 Dec/)).toBeInTheDocument();
  rerender(<CaseChecks id="x" checks={[]} first={{ due_at: at, responded_at: null, status: "waiting" }} supervisor onChanged={() => {}} />);
  expect(screen.getByText(/A person has to answer by 30 Dec/)).toBeInTheDocument();
});
