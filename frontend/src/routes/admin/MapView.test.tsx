import { act, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import * as client from "../../api/client";

vi.mock("leaflet", () => {
  const layerGroup = () => ({ addTo: () => layerGroup(), remove: vi.fn() });
  const polygon = () => ({ bindPopup: () => ({ addTo: vi.fn(), openPopup: vi.fn() }) });
  const map = () => ({
    setView: () => ({ fitBounds: vi.fn() }),
    fitBounds: vi.fn(),
    flyTo: vi.fn(),
    invalidateSize: vi.fn(),
    remove: vi.fn(),
  });
  return {
    default: {
      map,
      tileLayer: () => ({ addTo: vi.fn(), on: vi.fn() }),
      layerGroup,
      polygon,
      circleMarker: polygon,
    },
  };
});

import { MapView } from "./MapView";

test("MapView renders hotspot cells and taluka-level sensitive count", async () => {
  vi.spyOn(client.api, "hotspots").mockResolvedValue({
    resolution: 7,
    cells: [{
      cell: "8760b25a9ffffff",
      center: [18.9, 77.1],
      boundary: [[18.9, 77.1], [18.91, 77.11], [18.9, 77.12]],
      taluka: "Loha",
      count: 3,
      open_count: 2,
      incident_count: 1,
      priority: "HIGH",
      top_category: "Roads",
    }],
    taluka_summary: [{ taluka: "Nanded", center: [19.16, 77.31], count: 1, open_count: 1, sensitive_count: 1 }],
  });
  render(<MapView />);
  expect(await screen.findByText(/Loha: 2 open \(HIGH\)/)).toBeInTheDocument();
  expect(screen.getByText(/Nanded: 1 sensitive \(taluka-only\)/)).toBeInTheDocument();
});


test("a new case appears without opening the page again, and a case with no known place is listed", async () => {
  vi.useFakeTimers();
  const none = { resolution: 7, cells: [], taluka_summary: [] };
  const load = vi.spyOn(client.api, "hotspots").mockResolvedValue(none);
  load.mockClear();
  render(<MapView />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(load).toHaveBeenCalledTimes(1);
  load.mockResolvedValue({ ...none, taluka_summary: [{ taluka: "Chandivali", center: null, count: 1, open_count: 1, sensitive_count: 0 }] });
  await act(() => vi.advanceTimersByTimeAsync(15_000));
  expect(screen.getByText(/Chandivali: 1 open \(place not known, not on the map\)/)).toBeInTheDocument();
  expect(screen.getByText(/^Live ·/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "Refresh" })).toBeInTheDocument();
  expect(screen.getByLabelText("Area size")).toBeInTheDocument();
  vi.useRealTimers();
});
