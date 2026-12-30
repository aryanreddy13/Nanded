import { act, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { HotspotsExt06 } from "./HotspotsExt06";

beforeEach(() => act(() => client.session.set({ token: "t", officer_id: "D002-O1", name: "S", department_id: "D002", level: 2 })));
afterEach(() => { act(() => client.session.clear()); vi.restoreAllMocks(); });

test("HotspotsExt06 distinguishes report count from distinct incidents and renders inspection recommendations", async () => {
  vi.spyOn(client.api, "ext06Hotspots").mockResolvedValue([
    {
      hotspot_id: "HS-C003-Loha-Station_Road", category_id: "C003", department_id: "D002",
      taluka: "Loha", locality: "Station Road", classification: "recurring",
      report_count: 5, distinct_incident_count: 3, recurrence_count: 2, post_repair_recurrences: 2,
      previous_repairs: 2, avg_interval_days: 91.5, blast_radius_km: 1.0,
      grievance_ids: ["NS-JAN", "NS-APR", "NS-JUL"], policy_version: 1, label: "recommendation",
    },
  ]);
  vi.spyOn(client.api, "ext06Inspections").mockResolvedValue([
    {
      id: 1, hotspot_id: "HS-C003-Loha-Station_Road", root_cause: "Possible recurring pipeline issue",
      department_id: "D002", supporting_grievance_ids: ["NS-JAN", "NS-APR", "NS-JUL"],
      suggested_scope: "Inspect Station Road pipeline", reason: "3 distinct incidents", status: "pending",
      task_id: null, decided_by: null, decision_note: null,
    },
  ]);

  render(<HotspotsExt06 onOpen={() => {}} version={0} />);
  expect(await screen.findAllByText(/Station Road, Loha/)).toHaveLength(2); // the place and its proposed inspection
  expect(screen.getByText(/5 reports/i)).toBeInTheDocument();
  expect(screen.getByText(/Possible recurring pipeline issue/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Approve & create task/i })).toBeInTheDocument();
  act(() => client.session.set({ token: "t", officer_id: "D002-O2", name: "O", department_id: "D002", level: 1 }));
  expect(screen.queryByRole("button", { name: /Approve & create task/i })).not.toBeInTheDocument();
});

const spot: client.Ext06Hotspot = {
  hotspot_id: "HS-C003-Loha-Station_Road", category_id: "C003", department_id: "D002", taluka: "Loha", locality: "Station Road", classification: "recurring",
  report_count: 5, distinct_incident_count: 3, recurrence_count: 2, post_repair_recurrences: 2, previous_repairs: 2, avg_interval_days: 91.5, blast_radius_km: 1.0,
  grievance_ids: ["NS-JAN"], policy_version: 1, label: "recommendation",
};

test("a recommendation is turned down only with a reason", async () => {
  vi.spyOn(client.api, "ext06Hotspots").mockResolvedValue([]);
  vi.spyOn(client.api, "ext06Inspections").mockResolvedValue([{ id: 1, hotspot_id: spot.hotspot_id, root_cause: "Pipeline", department_id: "D002", supporting_grievance_ids: [],
    suggested_scope: "Inspect", reason: "", status: "pending", task_id: null, decided_by: null, decision_note: null }]);
  const decide = vi.spyOn(client.api, "decideExt06Inspection").mockResolvedValue({ id: 1, status: "rejected", task_id: null });
  render(<HotspotsExt06 onOpen={() => {}} version={0} />);
  expect(await screen.findByRole("button", { name: "Reject" })).toBeDisabled();
  await userEvent.type(screen.getByLabelText("Your reason"), "Pipe was replaced");
  await userEvent.click(screen.getByRole("button", { name: "Reject" }));
  expect(decide).toHaveBeenCalledWith(1, { decision: "reject", note: "Pipe was replaced" });
});

test("a hotspot opens to its possible cause, and says what is not known", async () => {
  vi.spyOn(client.api, "ext06Hotspots").mockResolvedValue([spot]);
  vi.spyOn(client.api, "ext06Inspections").mockResolvedValue([]);
  const get = vi.spyOn(client.api, "ext06Hotspot").mockResolvedValue({ ...spot, blast_radius: { radius_km: 1, affected_cases: [{ grievance_id: "NS-NEAR", department_id: "D002", distance_km: 0.4, blast_score: 61, basis: "proximity_estimate", reason: "" }],
    affected_assets: [], missing_connectivity_data: true, other_departments: 2 },
    graph: { nodes: [], edges: [], hypotheses: [{ id: "rc", hypothesis: "Possible recurring underlying issue", supporting_grievance_ids: ["NS-JAN"], missing_information: ["verified graph"], alternative_explanations: ["Heavy rain"], confidence_method: "rule" }] } });
  render(<HotspotsExt06 onOpen={() => {}} version={0} />);
  await userEvent.click(await screen.findByRole("button", { name: /Possible cause/ }));
  expect(await screen.findByText(/Possible recurring underlying issue/)).toBeInTheDocument();
  expect(screen.getByText(/Heavy rain/)).toBeInTheDocument();
  expect(screen.getByText(/verified graph/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "NS-NEAR" })).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith(spot.hotspot_id);
});
