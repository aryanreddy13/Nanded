import { staff } from "../src/lib/staff";

jest.mock("expo-file-system", () => ({ File: function (this: { uri: string }, uri: string) { this.uri = uri; } }));

const real = global.fetch;
let append: jest.SpyInstance;
beforeEach(() => { append = jest.spyOn(FormData.prototype, "append").mockImplementation(() => {}); global.fetch = jest.fn(async () => ({ ok: true, status: 200, json: async () => ({}) })) as never; });
afterEach(() => { append.mockRestore(); global.fetch = real; });
const asked = () => { const [url, init] = jest.mocked(global.fetch).mock.calls[0]; return [String(url).replace(/^.*?(?=\/api)/, ""), init?.method, init?.body] as const; };

test("a closure report carries the officer, the words and each photo with its stage", async () => {
  await staff.closureReport("NS-1", { officer_id: "D001-O2", action_text: "Filled it", photos: [{ uri: "file:///a.jpg", stage: "before" }, { uri: "file:///b.jpg", stage: "after" }] });
  expect(append.mock.calls).toEqual([["officer_id", "D001-O2"], ["action_text", "Filled it"], ["stages", "before"], ["files", { uri: "file:///a.jpg" }], ["stages", "after"], ["files", { uri: "file:///b.jpg" }]]);
  expect(asked()[0]).toBe("/api/grievances/NS-1/closure-report");
});

