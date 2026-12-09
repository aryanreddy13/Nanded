import { ApiError } from "./client";

test("ApiError shows the server's citizen-facing message", () => {
  const e = new ApiError(422, { code: "draft_too_long", max_chars: 2000, message: "तुमची तक्रार आधीच खूप मोठी आहे" });
  expect(e.message).toBe("तुमची तक्रार आधीच खूप मोठी आहे");
  expect(new ApiError(404, "draft not found").message).toBe("draft not found");
});
