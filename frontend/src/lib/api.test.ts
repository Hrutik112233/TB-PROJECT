import { afterEach, describe, expect, it, vi } from "vitest";
import { api, ApiError, setAccessToken } from "./api";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(body === undefined ? null : JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

afterEach(() => {
  vi.restoreAllMocks();
  setAccessToken(null);
});

describe("api", () => {
  it("surfaces the detail string from a problem response", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(422, {
      title: "validation failed", status: 422, detail: "symptom questionnaire is incomplete",
    }));
    const err = (await api("/encounters/x/submit", { method: "POST" }).catch((e: unknown) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(422);
    expect(err.message).toBe("symptom questionnaire is incomplete");
  });

  it("surfaces the title and code from a structured detail", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(422, {
      title: "validation failed",
      detail: { title: "insufficient usable audio", code: "INSUFFICIENT_USABLE_AUDIO" },
    }));
    const err = (await api("/encounters/x/submit", { method: "POST" }).catch((e: unknown) => e)) as ApiError;
    expect(err.message).toBe("insufficient usable audio");
    expect(err.code).toBe("INSUFFICIENT_USABLE_AUDIO");
  });

  it("retries once after refreshing the access token on 401", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(jsonResponse(401, { detail: "expired" }))
      .mockResolvedValueOnce(jsonResponse(200, { access_token: "new-token", user: {} }))
      .mockResolvedValueOnce(jsonResponse(200, { ok: true }));
    setAccessToken("old-token");
    const result = await api<{ ok: boolean }>("/me");
    expect(result.ok).toBe(true);
    const retried = fetchMock.mock.calls[2][1] as RequestInit;
    expect((retried.headers as Record<string, string>)["Authorization"]).toBe("Bearer new-token");
  });

  it("does not loop when the refresh itself fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValue(jsonResponse(401, { detail: "nope" }));
    await expect(api("/me")).rejects.toMatchObject({ status: 401 });
  });
});
