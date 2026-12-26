import { beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useLocation } from "react-router-dom";
import PresentationMode from "./PresentationMode";
import { newDemoSession, saveDemoSession } from "../api/demoUtils";

const mocks = vi.hoisted(() => ({
  demoPreflight: vi.fn(),
  readyz: vi.fn(),
  projectMeta: vi.fn(),
  projectRuns: vi.fn(),
  healthz: vi.fn(),
}));

vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      ...original.api,
      demoPreflight: mocks.demoPreflight,
      readyz: mocks.readyz,
      projectMeta: mocks.projectMeta,
      projectRuns: mocks.projectRuns,
      healthz: mocks.healthz,
    },
  };
});

function LocationProbe() {
  const location = useLocation();
  return <span data-testid="location">{location.pathname}{location.search}</span>;
}

function renderPage() {
  return render(
    <MemoryRouter initialEntries={["/presentation"]}>
      <PresentationMode />
      <LocationProbe />
    </MemoryRouter>,
  );
}

const readyPayload = {
  ready: true,
  checks: {
    database: { ok: true, detail: "ok" },
    output_dir: { ok: true, detail: "writable" },
  },
  backend: { version: "2.2.0", build_sha: "abcdef1234567890", build_time: "local" },
};

const preflightPayload = {
  ready: true,
  offline_fallback: true,
  checks: { model_key: { ok: true, detail: "missing — offline fallback" } },
  checklist: { report_export: { ok: true, detail: "available" } },
};

describe("PresentationMode", () => {
  beforeEach(() => {
    localStorage.clear();
    mocks.demoPreflight.mockReset().mockResolvedValue(preflightPayload);
    mocks.readyz.mockReset().mockResolvedValue(readyPayload);
    mocks.healthz.mockReset().mockResolvedValue({ ok: true, backend: readyPayload.backend });
    mocks.projectMeta.mockReset();
    mocks.projectRuns.mockReset();
  });

  it("clearly labels local offline mode and guides the presenter to demo setup", async () => {
    renderPage();
    expect(await screen.findByText("Offline scripted mode")).toBeInTheDocument();
    expect(screen.getByText(/must not be described as live AI execution/i))
      .toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Set up synthetic demo/i }));
    expect(screen.getByTestId("location")).toHaveTextContent("/demo");
  });

  it("only links an active project after verifying its synthetic server marker", async () => {
    saveDemoSession(newDemoSession("demo_flawed_test1", "flawed"));
    mocks.projectMeta.mockResolvedValue({
      fieldproof_demo: true,
      data_classification: "synthetic",
      demo_scenario: "flawed",
    });
    mocks.projectRuns.mockResolvedValue([{
      api_run_id: "run-123",
      run_id: "internal-123",
      project: "demo_flawed_test1",
      status: "awaiting_approval",
      mode: "offline",
    }]);

    renderPage();
    expect(await screen.findByText("demo_flawed_test1")).toBeInTheDocument();
    expect(screen.getByText("Verified synthetic marker")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Open latest audit/i }));
    await waitFor(() => expect(screen.getByTestId("location")).toHaveTextContent(
      "/projects/demo_flawed_test1/audit/summary?run=run-123",
    ));
  });

  it("labels the selected audit using its server-reported live mode", async () => {
    saveDemoSession(newDemoSession("demo_clean_live1", "clean"));
    mocks.projectMeta.mockResolvedValue({
      fieldproof_demo: true,
      data_classification: "synthetic",
      demo_scenario: "clean",
    });
    mocks.projectRuns.mockResolvedValue([{
      api_run_id: "live-run-123",
      run_id: "internal-live-123",
      project: "demo_clean_live1",
      status: "awaiting_approval",
      mode: "live",
    }]);

    renderPage();
    expect(await screen.findByText("demo_clean_live1")).toBeInTheDocument();
    expect(screen.getByText("Live", { selector: ".ui-badge" })).toBeInTheDocument();
  });

  it("does not expose a stale localStorage project if the server marker is absent", async () => {
    saveDemoSession(newDemoSession("not-a-demo", "flawed"));
    mocks.projectMeta.mockResolvedValue({
      fieldproof_demo: false,
      data_classification: "real",
    });

    renderPage();
    await waitFor(() => expect(screen.getByText("No active demo")).toBeInTheDocument());
    expect(screen.queryByText("not-a-demo")).not.toBeInTheDocument();
  });
});
