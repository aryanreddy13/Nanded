import { act, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import { LiveTime } from "./LiveTime";

test("the time runs by itself, and a broken connection is not called live", async () => {
  vi.useFakeTimers({ now: new Date("2026-12-31T04:30:00Z") });
  const read = new Date();
  const { rerender } = render(<LiveTime read={read} failed={false} />);
  expect(screen.getByText(/^Live · 10:00:00/)).toBeInTheDocument();
  await act(() => vi.advanceTimersByTimeAsync(3000));
  expect(screen.getByText(/^Live · 10:00:03/)).toBeInTheDocument();
  rerender(<LiveTime read={read} failed />);
  await act(() => vi.advanceTimersByTimeAsync(2000));
  expect(screen.getByText(/^Not live, last read at 10:00:00/)).toBeInTheDocument();
  vi.useRealTimers();
});
