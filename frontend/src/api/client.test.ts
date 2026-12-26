import { describe, it, expect, vi, beforeEach } from "vitest";
import { api, ApiError } from "./client";

// Minimal localStorage stub — vitest runs in node, not a browser.
const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
});

function mockResponse(status: number, body: any, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...headers },
  });
}

describe("api error normalization", () => {
  beforeEach(() => { store.clear(); });

  it("maps 429 to a friendly pause message with Retry-After", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      mockResponse(429,
        { detail: { code: "UPLOAD_RATE_LIMITED",
                    message: "Too many files are being uploaded.",
                    retry_after_seconds: 60 } },
        { "Retry-After": "60" })));
    const err = await api.uploadFile("p", new File(["x"], "a.png"), "a.png", "photos")
      .catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(429);
    expect(err.code).toBe("UPLOAD_RATE_LIMITED");
    expect(err.retryAfterSeconds).toBe(60);
    expect(err.message).toContain("Too many files");
  });

  it("maps 409 to a duplicate-file message", async () => {
    vi.stubGlobal("fetch", vi.fn(async () =>
      mockResponse(409, { detail: { code: "ALREADY_EXISTS",
        message: "'a.png' already exists; existing evidence was preserved." } })));
    const err = await api.uploadFile("p", new File(["x"], "a.png"))
      .catch((e) => e);
    expect(err.status).toBe(409);
    expect(err.message).toContain("already exists");
  });

  it("maps 401 and clears the stored token", async () => {
    store.set("fp_token", "tok");
    vi.stubGlobal("fetch", vi.fn(async () =>
      mockResponse(401, { detail: "invalid or missing credentials" })));
    const err = await api.listProjects().catch((e) => e);
    expect(err.status).toBe(401);
    expect(err.message).toContain("sign in");
    expect(store.get("fp_token")).toBeUndefined();
  });

  it("distinguishes network failure from server errors", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("fetch failed"); }));
    const err = await api.listProjects().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.network).toBe(true);
    expect(err.message).toContain("Cannot reach");
  });

  it("returns readiness diagnostics for the expected 503 not-ready response", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => mockResponse(503, {
      ready: false,
      checks: { database: { ok: true, detail: "ok" },
                 output_dir: { ok: false, detail: "not writable" } },
      backend: { version: "2.2.0", build_sha: "local" },
    })));
    const result = await api.readyz();
    expect(result.ready).toBe(false);
    expect(result.checks.output_dir.ok).toBe(false);
    expect(result.checks.output_dir.detail).toBe("not writable");
  });

  it("sends upload_mode in the multipart body", async () => {
    const fetchMock = vi.fn(async () => mockResponse(200, { stored: "a.png" }));
    vi.stubGlobal("fetch", fetchMock);
    await api.uploadFile("p", new File(["x"], "a.png"), "photos/a.png", "photos");
    const [, init] = fetchMock.mock.calls[0] as any;
    const fd = init.body as FormData;
    expect(fd.get("upload_mode")).toBe("photos");
    expect(fd.get("file")).toBeTruthy();
  });
});
