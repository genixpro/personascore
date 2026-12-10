// @module-tag unit
/**
 * Error text from the API: whatever shape a failed response's body has, the reader gets one plain sentence, and
 * never markup or a raw object.
 */
import { describe, expect, it } from "vitest";
import { errorDetail } from "./guards";

describe("errorDetail", () => {
  it("returns the server's detail text", () => {
    expect(errorDetail({ detail: "Project not found." }, "fallback"), "a string detail is the message").toBe(
      "Project not found.",
    );
  });

  it("joins request-validation errors into one sentence", () => {
    const body = {
      detail: [
        { loc: ["body", "name"], msg: "Field required", type: "missing" },
        { loc: ["body", "product_url"], msg: "Input should be a valid URL", type: "url_parsing" },
      ],
    };
    expect(errorDetail(body, "fallback"), "each field's problem is named, without FastAPI's 'body' prefix").toBe(
      "name: Field required; product_url: Input should be a valid URL",
    );
  });

  it("falls back when there is nothing usable", () => {
    expect(errorDetail(null, "Request failed (500)."), "no body").toBe("Request failed (500).");
    expect(errorDetail({ detail: "" }, "fallback"), "an empty detail").toBe("fallback");
    expect(errorDetail({ detail: { code: 1 } }, "fallback"), "a detail that is an object").toBe("fallback");
    expect(errorDetail({ message: "nope" }, "fallback"), "a body without a detail").toBe("fallback");
    expect(errorDetail({ detail: [] }, "fallback"), "an empty list of problems").toBe("fallback");
  });
});
