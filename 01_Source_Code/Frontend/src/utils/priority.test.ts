import { countdown } from "./priority";

test("the countdown follows the server's clock", () => {
  const now = "2026-12-30T10:00:00Z";
  expect(countdown("2027-01-03T12:00:00Z", now)).toEqual({ text: "4 days left", late: false });
  expect(countdown("2026-12-30T13:05:00Z", now)).toEqual({ text: "3 h 5 min left", late: false });
  expect(countdown("2026-12-30T09:30:00Z", now)).toEqual({ text: "30 min overdue", late: true });
});
