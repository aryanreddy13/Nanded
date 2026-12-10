import { render, screen } from "@testing-library/react";
import { vi } from "vitest";
import * as client from "../../api/client";
import { SilentZones } from "./SilentZones";

test("SilentZones flags zero-report quiet taluka for outreach alongside active neighbours", async () => {
  vi.spyOn(client.api, "silentZones").mockResolvedValue([
    { taluka: "Naigaon", observed: 0, expected: 3.89, ratio: 0, flagged: true, response_gap_days: -2, by_language: {} },
    { taluka: "Ardhapur", observed: 11, expected: 4.2, ratio: 2.6, flagged: false, response_gap_days: 0.4, by_language: { mr: 5, hi: 3, en: 3 } },
  ]);
  render(<SilentZones />);
  expect(await screen.findByText(/Flagged for outreach/i)).toBeInTheDocument();
  expect(screen.getByText("Naigaon")).toBeInTheDocument();
  expect(screen.getByText(/Ardhapur/i)).toBeInTheDocument();
});
