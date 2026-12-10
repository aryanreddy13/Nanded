import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, test, vi } from "vitest";
import { RootCauses } from "./RootCauses";

afterEach(() => vi.restoreAllMocks());

test("RootCauses renders force graph, masks sensitive nodes with lock, and opens asset side panel", async () => {
  const fetchMock = vi.fn(async (url: string) => {
    if (url.endsWith("/api/insights/graph")) {
      return new Response(
        JSON.stringify({
          nodes: [
            { id: "NS-1", kind: "complaint", label: "NS-1", sensitive: false, affected_citizens: 1 },
            { id: "NS-2", kind: "complaint", label: "", sensitive: true, affected_citizens: 1 },
            { id: "inc:INC-1", kind: "incident", label: "INC-1", affected_citizens: 2 },
            {
              id: "asset:Drain D-04 (Lahan)",
              kind: "asset",
              label: "Drain D-04 (Lahan)",
              affected_citizens: 8,
              case_ids: ["NS-1", "NS-2"],
              departments_involved: ["D003", "D019"],
              recurrence: 9,
              fcaw: {
                function: "root_cause",
                score: 0.87,
                tier: "Critical",
                label: "recommendation",
                contributions: { affected_citizens: 0.18, recurrence: 0.25, severity: 0.25, departments_involved: 0.19 },
              },
            },
            { id: "loc:Ardhapur/Lahan", kind: "location", label: "Ardhapur/Lahan", affected_citizens: 8 },
            { id: "dept:D003", kind: "department", label: "Sanitation Department", affected_citizens: 8 },
          ],
          edges: [
            { source: "NS-1", target: "inc:INC-1", rel: "LINKED_INCIDENT" },
            { source: "inc:INC-1", target: "asset:Drain D-04 (Lahan)", rel: "AFFECTS_ASSET" },
            { source: "NS-2", target: "asset:Drain D-04 (Lahan)", rel: "AFFECTS_ASSET" },
            { source: "asset:Drain D-04 (Lahan)", target: "loc:Ardhapur/Lahan", rel: "IN_LOCALITY" },
            { source: "loc:Ardhapur/Lahan", target: "dept:D003", rel: "SERVED_BY" },
          ],
          root_causes: [
            {
              id: "asset:Drain D-04 (Lahan)",
              asset_or_location: "Drain D-04 (Lahan)",
              case_ids: ["NS-1", "NS-2"],
              distinct_citizens: 8,
              recurrence: 9,
              severity: 1.0,
              departments_involved: ["D003", "D019"],
              fcaw: {
                function: "root_cause",
                score: 0.87,
                tier: "Critical",
                label: "recommendation",
                contributions: { affected_citizens: 0.18, recurrence: 0.25, severity: 0.25, departments_involved: 0.19 },
              },
            },
          ],
          label: "recommendation",
        }),
        { status: 200 },
      );
    }
    if (url.includes("/brief")) {
      return new Response(
        JSON.stringify({ id: "asset:Drain D-04 (Lahan)", brief: "Permanent fix brief for NS-1", label: "recommendation" }),
        { status: 200 },
      );
    }
    return new Response("{}", { status: 404 });
  });
  vi.stubGlobal("fetch", fetchMock);

  render(<RootCauses />);
  expect(await screen.findByRole("img", { name: /force graph/i })).toBeInTheDocument();

  const locked = screen.getByLabelText("Locked sensitive case");
  expect(locked).toBeInTheDocument();
  expect(screen.queryByText("NS-2")).not.toBeInTheDocument();

  const assetNode = document.querySelector('[data-node-id="asset:Drain D-04 (Lahan)"]')!;
  await userEvent.click(assetNode);

  await waitFor(() => {
    const panel = screen.getByTestId("asset-side-panel");
    expect(panel).toHaveTextContent("Drain D-04 (Lahan)");
    expect(panel).toHaveTextContent("0.87");
    expect(panel).toHaveTextContent("NS-1");
    expect(panel).toHaveTextContent("Permanent fix brief for NS-1");
  });
});
