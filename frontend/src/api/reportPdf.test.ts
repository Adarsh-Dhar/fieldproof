import { describe, it, expect, vi, beforeEach } from "vitest";
import { api, ApiError, getToken, setToken } from "./client";

// SSO is not under test here — keep getAuth0Token from issuing its own
// /auth/config fetch ahead of the API call being asserted.
vi.mock("../auth0", () => ({
  getAuth0Token: vi.fn(async () => null),
}));

// Minimal localStorage stub — vitest runs in node, not a browser.
const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
});

function pdfResponse(status = 200, bytes = "%PDF-1.7 fake") {
  return new Response(bytes, {
    status,
    headers: { "content-type": "application/pdf" },
  });
}

describe("api.reportPdf", () => {
  beforeEach(() => { store.clear(); });

  it("returns a Blob for a successful PDF download", async () => {
    const fetchMock = vi.fn(async (_url: any, _init?: any) => pdfResponse());
    vi.stubGlobal("fetch", fetchMock);
    const blob = await api.reportPdf("run-1");
    expect(blob).toBeInstanceOf(Blob);
    expect(blob.type).toBe("application/pdf");
    expect(fetchMock).toHaveBeenCalledOnce();
    const url = fetchMock.mock.calls[0][0] as unknown as string;
    expect(url).toContain("/runs/run-1/report.pdf");
    expect(url).toContain("include_precise_observation_locations=false");
  });

  it("sends the bearer token and encodes the run id", async () => {
    setToken("tok-123");
    const fetchMock = vi.fn(async (_url: any, _init?: any) => pdfResponse());
    vi.stubGlobal("fetch", fetchMock);
    await api.reportPdf("run/with space");
    const [url, init] = fetchMock.mock.calls[0] as any[];
    expect(url).toContain("/runs/run%2Fwith%20space/report.pdf");
    expect(init.headers.Authorization).toBe("Bearer tok-123");
  });

  it("passes the precise-location option through", async () => {
    const fetchMock = vi.fn(async (_url: any, _init?: any) => pdfResponse());
    vi.stubGlobal("fetch", fetchMock);
    await api.reportPdf("run-1", true);
    const url = fetchMock.mock.calls[0][0] as unknown as string;
    expect(url).toContain("include_precise_observation_locations=true");
  });

  it("clears the session token on 401", async () => {
    setToken("tok-123");
    vi.stubGlobal("fetch", vi.fn(async (_url: any, _init?: any) =>
      new Response(JSON.stringify({ detail: "invalid or missing credentials" }),
        { status: 401, headers: { "content-type": "application/json" } })));
    const err = await api.reportPdf("run-1").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(401);
    expect(getToken()).toBe("");
  });

  it("handles non-JSON error bodies", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_url: any, _init?: any) =>
      new Response("<html>Bad Gateway</html>", { status: 502 })));
    const err = await api.reportPdf("run-1").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(502);
  });

  it("surfaces network failures as NETWORK_ERROR", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new Error("down"); }));
    const err = await api.reportPdf("run-1").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("NETWORK_ERROR");
    expect(err.network).toBe(true);
  });

  it("does not break the text report endpoint", async () => {
    vi.stubGlobal("fetch", vi.fn(async (_url: any, _init?: any) =>
      new Response("# FieldProof evidence audit", {
        status: 200, headers: { "content-type": "text/plain" } })));
    const text = await api.report("run-1");
    expect(text).toContain("FieldProof evidence audit");
  });
});
