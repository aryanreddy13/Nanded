import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import { Admin } from "./Admin";

test("Admin sidebar navigates and Login as dropdown lists roster officers", async () => {
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
  vi.spyOn(client.api, "queue").mockResolvedValue([]);
  vi.spyOn(client.api, "reviewQueue").mockResolvedValue([]);
  vi.spyOn(client.api, "incidents").mockResolvedValue([]);
  vi.spyOn(client.api, "alerts").mockResolvedValue([]);
  vi.spyOn(client.api, "workload").mockResolvedValue([
    { officer_id: "D001-O1", name: "Ganesh Kulkarni (Demo)", department_id: "D001", level: 2, open: 1, max_load: 15 },
    { officer_id: "D001-O2", name: "Mahesh Gaikwad (Demo)", department_id: "D001", level: 1, open: 0, max_load: 10 },
  ]);

  render(<Admin />);
  const select = await screen.findByLabelText(/Login as \(demo login\)/i);
  expect(select).toBeInTheDocument();
  expect(await screen.findByText(/D001-O2 · Mahesh Gaikwad/)).toBeInTheDocument();
  await userEvent.selectOptions(select, "D001-O2");
  expect(client.userId.get()).toBe("D001-O2");

  expect(screen.getByRole("navigation", { name: /admin sections/i })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Settings" }));
  expect(screen.getByRole("button", { name: "college" })).toBeInTheDocument();
});
