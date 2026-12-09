import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import * as client from "../../api/client";
import { Admin } from "./Admin";

test("Admin sidebar navigates across sections including Settings domain switch", async () => {
  vi.spyOn(client.api, "health").mockResolvedValue({ status: "ok", app: "Nyaya Setu", domain: "district" });
  vi.spyOn(client.api, "queue").mockResolvedValue([]);
  vi.spyOn(client.api, "workload").mockResolvedValue([]);

  render(<Admin />);
  expect(screen.getByRole("navigation", { name: /admin sections/i })).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: "Settings" }));
  expect(await screen.findByText(/Officer user ID/i)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "college" })).toBeInTheDocument();
});
