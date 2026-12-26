import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import { Chat } from "./Chat";
import { SevakAI } from "./SevakAI";

beforeEach(() => { sessionStorage.clear(); localStorage.clear(); });
afterEach(() => vi.restoreAllMocks());

function CitizenWithCarry() {
  const st = useLocation().state as { carryText?: string } | null;
  return <Chat initialText={st?.carryText} />;
}

function renderWithRoutes() {
  return render(
    <MemoryRouter initialEntries={["/sevak"]}>
      <Routes>
        <Route path="/sevak" element={<SevakAI />} />
        <Route path="/citizen" element={<CitizenWithCarry />} />
        <Route path="/track" element={<div>Track screen</div>} />
      </Routes>
    </MemoryRouter>
  );
}

test("Sevak AI carries complaint text to Register without auto-submitting, handles masked token and SOS", async () => {
  const submitSpy = vi.spyOn(client.api, "submit");
  const spy = vi.spyOn(client.api, "sevakChat")
    .mockResolvedValueOnce({
      reply: "This looks like a road complaint.", language: "en", intent: "complaint",
      actions: ["register"], carry_text: "Broken drain cover near market",
      needs_token: false, token_invalid: false, status_restricted: false,
      emergency: false, fallback: false, demo_data: true,
    })
    .mockResolvedValueOnce({
      reply: "Complaint NS-000002 is confidential.", language: "en", intent: "status",
      actions: [], grievance_id: "NS-000002", needs_token: true, token_invalid: false, status_restricted: false,
      emergency: false, fallback: false, demo_data: true,
    })
    .mockResolvedValueOnce({
      reply: "Danger detected. Call 108/112 or hold SOS.", language: "en", intent: "emergency",
      actions: ["sos", "call_108", "call_112"], needs_token: false, token_invalid: false, status_restricted: false,
      emergency: true, fallback: false, demo_data: true,
    });

  renderWithRoutes();
  expect(screen.queryByRole("button", { name: /Speak/i })).not.toBeInTheDocument();

  const box = screen.getByRole("textbox", { name: /Ask Sevak AI/i });
  await userEvent.type(box, "Broken drain cover near market");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByText("This looks like a road complaint.")).toBeInTheDocument();

  // Token prompt uses masked password field
  await userEvent.type(box, "Check NS-000002");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  const tokInput = await screen.findByLabelText(/Private case token/i);
  expect(tokInput).toHaveAttribute("type", "password");

  // Emergency shows 108/112 + SOS button and NEVER auto-submits or sends alert
  await userEvent.type(box, "chest pain");
  await userEvent.click(screen.getByRole("button", { name: "Ask" }));
  expect(await screen.findByRole("button", { name: /SOS: life in danger now/i })).toBeInTheDocument();
  expect(spy).toHaveBeenCalledTimes(3);

  // Carry text over to Register tab cleanly
  await userEvent.click(screen.getByRole("button", { name: "Carry to Register" }));
  const regBox = await screen.findByRole("textbox", { name: "Describe your problem…" }) as HTMLTextAreaElement;
  expect(regBox.value).toBe("Broken drain cover near market");
  expect(submitSpy).not.toHaveBeenCalled();
});
