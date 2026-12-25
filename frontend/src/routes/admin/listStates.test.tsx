import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, vi } from "vitest";
import * as client from "../../api/client";
import { Queue } from "./Queue";
import { SilentZones } from "./SilentZones";

afterEach(() => vi.restoreAllMocks());

test("a list that fails to load shows an error and can be tried again", async () => {
  vi.spyOn(client.api, "silentZones").mockRejectedValueOnce(new Error("down")).mockResolvedValueOnce([
    { taluka: "Kinwat", observed: 2, expected: 9, ratio: 0.22, flagged: true, response_gap_days: 3, by_language: {} },
  ]);
  render(<SilentZones />);
  expect(await screen.findByRole("alert")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Try again" }));
  expect(await screen.findByText("Kinwat")).toBeInTheDocument();
});

test("filters that match nothing can be cleared", async () => {
  vi.spyOn(client.api, "queue").mockResolvedValue([{
    grievance_id: "NS-000001", category_id: "C001", department_id: "D001", officer_id: null, taluka: "Loha", priority: "HIGH",
    priority_score: 0.5, status: "HUMAN_REVIEW", summary_en: "Pothole", sentiment: null, sensitive: false, policy_reason: null,
    confidence: { value: 0.9, label: "recommendation" }, submitted_at: "2026-12-01T10:00:00Z", due_at: "2026-12-02T10:00:00Z",
  }]);
  render(<Queue onOpen={() => {}} />);
  await screen.findByText("NS-000001");
  await userEvent.type(screen.getByRole("searchbox"), "zzz");
  expect(screen.queryByText("NS-000001")).not.toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Clear filters" }));
  expect(screen.getByText("NS-000001")).toBeInTheDocument();
});
