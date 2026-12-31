import { afterEach, vi } from "vitest";
import { ApiError, api, session, type OfficerSession } from "./client";

const OFFICER: OfficerSession = { token: "tok", officer_id: "D001-O1", name: "Ganesh", department_id: "D001", level: 2 };

afterEach(() => { vi.unstubAllGlobals(); session.clear(); });

const reply = (status: number, body: unknown) => vi.fn().mockResolvedValue(new Response(JSON.stringify(body), { status }));

test("ApiError shows the server's citizen-facing message", () => {
  const e = new ApiError(422, { code: "draft_too_long", max_chars: 2000, message: "तुमची तक्रार आधीच खूप मोठी आहे" });
  expect(e.message).toBe("तुमची तक्रार आधीच खूप मोठी आहे");
  expect(new ApiError(404, "draft not found").message).toBe("draft not found");
});

test("login stores the session and staff calls send its token, citizen calls do not", async () => {
  vi.stubGlobal("fetch", reply(200, OFFICER));
  await api.login("D001-O1", "pw");
  expect(session.get()).toEqual(OFFICER);

  const f = reply(200, []);
  vi.stubGlobal("fetch", f);
  await api.queue();
  expect(f.mock.calls[0][1].headers.Authorization).toBe("Bearer tok");

  const g = reply(200, {});
  vi.stubGlobal("fetch", g);
  await api.confirmResolution("NS-000001", { phone: "9876543210" });
  expect(g.mock.calls[0][1].headers.Authorization).toBeUndefined();
});

test("an expired login clears the session", async () => {
  session.set(OFFICER);
  vi.stubGlobal("fetch", reply(401, { detail: "officer login required" }));
  await expect(api.queue()).rejects.toThrow("officer login required");
  expect(session.get()).toBeNull();
});
