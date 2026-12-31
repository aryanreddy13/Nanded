import { act, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, vi } from "vitest";
import * as client from "../../api/client";
import * as sound from "../../utils/beep";
import { NewTask } from "./NewTask";

beforeEach(() => { localStorage.clear(); vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); vi.restoreAllMocks(); });

test("a department hears a beep and sees the case when work is assigned, once", async () => {
  const beep = vi.spyOn(sound, "beep").mockImplementation(() => {});
  const ask = vi.spyOn(client.api, "newTasks")
    .mockResolvedValueOnce({ latest: 4, tasks: [] })
    .mockResolvedValueOnce({ latest: 9, tasks: [{ id: 9, kind: "assigned", grievance_id: "NS-000004", at: "" }] })
    .mockResolvedValue({ latest: 9, tasks: [] });
  const onNew = vi.fn(), onOpen = vi.fn();
  render(<NewTask officer="D001" onNew={onNew} onOpen={onOpen} />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  expect(beep).not.toHaveBeenCalled();
  await act(() => vi.advanceTimersByTimeAsync(5000));
  expect(ask).toHaveBeenLastCalledWith(4);
  expect(screen.getByRole("alert")).toHaveTextContent("New case to accept: NS-000004");
  await act(() => vi.advanceTimersByTimeAsync(10000));
  expect(ask).toHaveBeenLastCalledWith(9);
  expect(beep).toHaveBeenCalledTimes(1);
  expect(onNew).toHaveBeenCalledTimes(1);
  act(() => screen.getByRole("button", { name: "NS-000004" }).click());
  expect(onOpen).toHaveBeenCalledWith("NS-000004");
  expect(screen.getByRole("alert")).toBeEmptyDOMElement();
});

test("words added by a citizen are announced as such, not as new work", async () => {
  vi.spyOn(sound, "beep").mockImplementation(() => {});
  vi.spyOn(client.api, "newTasks").mockResolvedValueOnce({ latest: 3, tasks: [
    { id: 2, kind: "citizen_update", grievance_id: "NS-000010", at: "" }, { id: 3, kind: "citizen_urgent", grievance_id: "NS-000011", at: "" }] }).mockResolvedValue({ latest: 3, tasks: [] });
  render(<NewTask officer="D001" onNew={vi.fn()} onOpen={vi.fn()} />);
  await act(() => vi.advanceTimersByTimeAsync(0));
  const box = screen.getByRole("alert");
  expect(box).toHaveTextContent("News from citizens");
  expect(box).toHaveTextContent("The citizen added something: NS-000010");
  expect(box).toHaveTextContent("Citizen says urgent: NS-000011");
});
