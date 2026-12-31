import { ApiError, api, serverAddress } from "../src/lib/api";

jest.mock("expo-file-system", () => ({ File: function (this: { uri: string }, uri: string) { this.uri = uri; } }));

const real = global.fetch;
afterEach(() => { global.fetch = real; });

test("the server is on the computer the app is loaded from, unless set", () => {
  expect(serverAddress(undefined, "192.168.1.5:8081")).toBe("http://192.168.1.5:8000");
  expect(serverAddress(undefined, undefined)).toBe("http://localhost:8000");
  expect(serverAddress("https://nyaya.example/", "192.168.1.5:8081")).toBe("https://nyaya.example");
});

test("a recording is uploaded as a file, leaving out what is not known yet", async () => {
  const append = jest.spyOn(FormData.prototype, "append").mockImplementation(() => {});
  global.fetch = jest.fn(async () => ({ ok: true, json: async () => ({}) })) as never;
  await api.draftAudio({ session_id: "s", language: "hi", draft_id: undefined, audio: "file:///v.m4a" });
  expect(append.mock.calls).toEqual([["session_id", "s"], ["language", "hi"], ["audio", { uri: "file:///v.m4a" }]]);
  expect(jest.mocked(global.fetch).mock.calls[0][1]).toEqual(expect.objectContaining({ headers: {} }));
  append.mockRestore();
});

test("the server's own words are kept when it refuses", async () => {
  global.fetch = jest.fn(async () => ({ ok: false, status: 409, json: async () => ({ detail: { message: "Taluka needed" } }) })) as never;
  const refusal = api.grievance("NS-1");
  await expect(refusal).rejects.toBeInstanceOf(ApiError);
  await expect(refusal).rejects.toMatchObject({ status: 409, message: "Taluka needed" });
});
