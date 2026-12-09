import { act, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import * as client from "../../api/client";
import { TimeLapse } from "./TimeLapse";

test("TimeLapse advances periods on play", async () => {
  vi.useFakeTimers();
  vi.spyOn(client.api, "timeline").mockResolvedValue([
    { period: "2026-W01", total: 5, open: 2, resolved: 3, by_taluka: { Loha: 5 }, by_status: { Resolved: 3 } },
    { period: "2026-W02", total: 8, open: 4, resolved: 4, by_taluka: { Nanded: 8 }, by_status: { Resolved: 4 } },
  ]);
  render(<TimeLapse />);
  await act(async () => {
    await Promise.resolve();
  });
  expect(screen.getByText(/Period: 2026-W01/)).toBeInTheDocument();
  await act(async () => {
    screen.getByRole("button", { name: /play/i }).click();
  });
  await act(async () => {
    vi.advanceTimersByTime(650);
  });
  expect(screen.getByText(/Period: 2026-W02/)).toBeInTheDocument();
  vi.useRealTimers();
});
