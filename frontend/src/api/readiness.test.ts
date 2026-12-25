import { describe, it, expect, vi, beforeEach } from "vitest";
import { api, ApiError, type ProjectReadiness, type ReadinessCheck }
  from "./client";

// SSO is not under test here — keep getAuth0Token from issuing its own
// /auth/config fetch ahead of the API call being asserted.
vi.mock("../auth0", () => ({
  getAuth0Token: vi.fn(async () => null),
}));
import { STATUS_LABEL, groupChecksByCategory, corrections }
  from "../pages/EvidenceReadiness";
import { auditBlocked, startDisabled, startErrorMessage,
         warningsNeedAck } from "../pages/auditGate";

// Minimal localStorage stub — vitest runs in node, not a browser.
const store = new Map<string, string>();
vi.stubGlobal("localStorage", {
  getItem: (k: string) => store.get(k) ?? null,
  setItem: (k: string, v: string) => void store.set(k, v),
  removeItem: (k: string) => void store.delete(k),
});

function mockResponse(status: number, body: any) {
  return new Response(JSON.stringify(body), {
    status, headers: { "content-type": "application/json" },
  });
}

const check = (over: Partial<ReadinessCheck>): ReadinessCheck => ({
  id: "c", category: "Required evidence", title: "t", status: "passed",
  message: "m", ...over,
});

const readiness = (over: Partial<ProjectReadiness>): ProjectReadiness => ({
  project: "p-1", status: "ready", checked_at: "2026-12-24T12:00:00Z",
  manifest_sha256: "ab".repeat(32),
  summary: { passed: 3, warnings: 0, blockers: 0 },
  checks: [], files: [], ...over,
});

describe("api.readiness", () => {
  beforeEach(() => { store.clear(); });

  it("GETs the readiness endpoint and returns the payload", async () => {
    const payload = readiness({ status: "ready_with_warnings" });
    const fetchMock = vi.fn(async () => mockResponse(200, payload));
    vi.stubGlobal("fetch", fetchMock);
    const r = await api.readiness("p-1");
    expect(r.status).toBe("ready_with_warnings");
    const [url] = fetchMock.mock.calls[0] as any;
    expect(String(url)).toContain("/projects/p-1/readiness");
  });

  it("surfaces READINESS_BLOCKED as an ApiError", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => mockResponse(409, {
      detail: { code: "READINESS_BLOCKED",
                message: "Project evidence has technical blockers." } })));
    const err = await api.readiness("p").catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.code).toBe("READINESS_BLOCKED");
    expect(err.status).toBe(409);
  });
});

describe("readiness view helpers", () => {
  it("labels all three statuses", () => {
    expect(STATUS_LABEL.ready).toBe("Ready");
    expect(STATUS_LABEL.ready_with_warnings).toBe("Ready with warnings");
    expect(STATUS_LABEL.blocked).toBe("Blocked");
  });

  it("groups checks by category in display order", () => {
    const groups = groupChecksByCategory([
      check({ id: "a", category: "File inventory" }),
      check({ id: "b", category: "Project configuration" }),
      check({ id: "c", category: "Required evidence" }),
    ]);
    expect(groups.map(([cat]) => cat)).toEqual([
      "Project configuration", "Required evidence", "File inventory"]);
  });

  it("corrections includes warnings and blockers, not passes", () => {
    const fixes = corrections([
      check({ id: "p", status: "passed" }),
      check({ id: "w", status: "warning" }),
      check({ id: "b", status: "blocker" }),
    ]);
    expect(fixes.map((c) => c.id)).toEqual(["w", "b"]);
  });

  it("empty checks yield no corrections (empty-project safe)", () => {
    expect(corrections([])).toEqual([]);
    expect(groupChecksByCategory([])).toEqual([]);
  });
});

describe("audit start gating", () => {
  it("ready projects can start without acknowledgement", () => {
    const r = readiness({ status: "ready" });
    expect(auditBlocked(r)).toBe(false);
    expect(warningsNeedAck(r)).toBe(false);
    expect(startDisabled(r, false)).toBe(false);
  });

  it("blocked projects can never start", () => {
    const r = readiness({ status: "blocked" });
    expect(auditBlocked(r)).toBe(true);
    expect(startDisabled(r, true)).toBe(true);
    expect(startDisabled(r, false)).toBe(true);
  });

  it("warnings require acknowledgement before start", () => {
    const r = readiness({ status: "ready_with_warnings" });
    expect(warningsNeedAck(r)).toBe(true);
    expect(startDisabled(r, false)).toBe(true);
    expect(startDisabled(r, true)).toBe(false);
  });

  it("null readiness does not disable the button (fresh check on start)", () => {
    expect(startDisabled(null, false)).toBe(false);
  });

  it("maps server readiness error codes to human messages", () => {
    expect(startErrorMessage("READINESS_BLOCKED", null)).toContain("blockers");
    expect(startErrorMessage("READINESS_ACK_REQUIRED", null))
      .toContain("acknowledgement");
    expect(startErrorMessage("OTHER", null)).toBe("");
    // falls back to local readiness state when no code is given
    expect(startErrorMessage(undefined,
      readiness({ status: "blocked" }))).toContain("blockers");
    expect(startErrorMessage(undefined,
      readiness({ status: "ready_with_warnings" })))
      .toContain("warnings");
  });
});
