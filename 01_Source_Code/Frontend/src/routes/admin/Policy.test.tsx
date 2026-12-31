import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { ApiError, api, type PolicyChecked, type PolicyOverview } from "../../api/client";
import { Policy } from "./Policy";

const overview = (active = 1): PolicyOverview => ({
  domain: "district", active, next: active + 1, counts: { categories: 30, departments: 20, local_rules: 0, fields: 0 },
  versions: [{ version: 1, applied_by: "shipped files", applied_at: "2026-12-29T10:00:00Z", digest: "abc", summary: {}, active: active === 1 }],
  attempts: [], supplied: [{ name: "V2", version: 2, applied: false, broken_example: false }, { name: "invalid_V3/missing_column.csv", version: 3, applied: false, broken_example: true }],
  cache: { kind: "redis", reloads: 0 },
});
const valid: PolicyChecked = {
  result: "valid", version: 2, active: 1, warnings: [], open_cases_total: 1,
  open_cases: [{ grievance_id: "NND-2026-000123", department: ["Public Works Department (D001)", "Road Inspection Cell (D021)"], officer: ["D001-O2", "D021-O2"], due_at: ["2026-01-06T09:30:00Z", "2026-01-05T09:30:00Z"], asks: ["landmark"] }],
  differences: {
    categories: [{ category_id: "C001", name: "Roads / Potholes", new: false, department: ["Public Works Department", "Road Inspection Cell"], sla_days: [5, 4], rework_sla_days: [3, 3], fields_added: ["landmark"], fields_removed: [] }],
    departments_added: ["Road Inspection Cell (D021)"], departments_removed: [], fields_removed: [], fields_changed: [],
    fields_added: [{ field_id: "landmark", prompt: "Nearest public landmark", type: "text", low: null, high: null, options: [] }], local_rules: { added: 160, removed: 0, changed: 0, total: 160 },
  },
};

afterEach(() => vi.restoreAllMocks());

test("an update is checked first, shows old and new, and is applied only on request", async () => {
  vi.spyOn(api, "policy").mockResolvedValue(overview());
  const check = vi.spyOn(api, "policyPreview").mockResolvedValue(valid);
  const apply = vi.spyOn(api, "policyApply").mockResolvedValue({ result: "applied", version: 2, active: 2, cases_changed: 1, open_cases: valid.open_cases });
  const open = vi.fn();
  render(<Policy onOpen={open} />);
  expect(await screen.findByText("V1 is in force")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "V2 (next)" }));
  expect(check).toHaveBeenCalledWith({ supplied: "V2" });
  const row = (await screen.findByText("C001")).closest("tr")!;
  expect(within(row).getByText("Road Inspection Cell")).toBeInTheDocument();
  expect(within(row).getByText("5")).toBeInTheDocument();
  expect(within(row).getByText("4")).toBeInTheDocument();
  expect(within(row).getByText("Added: landmark")).toBeInTheDocument();
  expect(apply).not.toHaveBeenCalled();
  await userEvent.click(screen.getByRole("button", { name: "Apply V2 now" }));
  expect(await screen.findByText(/V2 is in force. 1 open case was updated/)).toBeInTheDocument();
  const changed = screen.getByRole("button", { name: "NND-2026-000123" }).closest("tr")!;  // which case, and what is new in it
  expect(changed).toHaveTextContent("Road Inspection Cell (D021)");
  expect(changed).toHaveTextContent("5 Jan 2026");
  expect(changed).toHaveTextContent("landmark");
  await userEvent.click(within(changed).getByRole("button"));
  expect(open).toHaveBeenCalledWith("NND-2026-000123");
});

test("the updates say in which order they come", async () => {
  vi.spyOn(api, "policy").mockResolvedValue({ ...overview(2), supplied: [
    { name: "V2", version: 2, applied: true, broken_example: false }, { name: "V3", version: 3, applied: false, broken_example: false }, { name: "V4", version: 4, applied: false, broken_example: false }] });
  render(<Policy onOpen={() => {}} />);
  expect(await screen.findByRole("button", { name: "V2 (applied)" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "V3 (next)" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "V4 (after V3)" })).toBeInTheDocument();
});

test("files are sent with their version", async () => {
  vi.spyOn(api, "policy").mockResolvedValue(overview());
  const check = vi.spyOn(api, "policyPreview").mockResolvedValue({ result: "duplicate", version: 2, active: 2 });
  render(<Policy onOpen={() => {}} />);
  const file = new File(["x"], "fields.csv", { type: "text/csv" });
  await userEvent.upload(await screen.findByLabelText("The four CSV files"), file);
  await userEvent.click(screen.getByRole("button", { name: "Check update" }));
  expect(check).toHaveBeenCalledWith({ version: 2, files: [file] });
  expect(await screen.findByText(/already applied. Nothing was done a second time/)).toBeInTheDocument();
});

test("a rejected update says where and why, and what stays in force", async () => {
  vi.spyOn(api, "policy").mockResolvedValue(overview(2));
  const problems = [{ file: "grievance_category_master.csv", row: 9, column: "sla_days", message: "0 is not a whole number of days from 1 on" }];
  vi.spyOn(api, "policyPreview").mockResolvedValue({ result: "rejected", version: 3, active: 2, problems });
  vi.spyOn(api, "policyApply").mockRejectedValue(new ApiError(422, { code: "rejected", message: "no", problems, active: 2 }));
  render(<Policy onOpen={() => {}} />);
  await userEvent.click(await screen.findByRole("button", { name: "Broken V3: missing column" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("V2 stays in force and nothing was changed");
  expect(screen.getByText("0 is not a whole number of days from 1 on")).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Try to apply it" }));
  expect(await screen.findByRole("alert")).toHaveTextContent("V2 stays in force");
});
