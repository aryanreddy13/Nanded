import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { vi } from "vitest";
import { Ledger } from "./Ledger";
import * as client from "../../api/client";

test("Ledger view shows first broken seq", async () => {
  vi.spyOn(client.api, "head").mockResolvedValue({ date: "2026-12-09", hash: "a".repeat(64), seq: 12 });
  vi.spyOn(client.api, "verify").mockResolvedValue({ ok: false, checked: 12, first_broken_seq: 7 });
  render(<Ledger />);
  expect(await screen.findByText(/aaaaaaaa/)).toBeInTheDocument();
  await userEvent.click(screen.getByRole("button", { name: /verify chain/i }));
  expect(await screen.findByText(/broken at seq 7/i)).toBeInTheDocument();
});
