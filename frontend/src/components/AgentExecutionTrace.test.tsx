// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { api } from "../api/client";
import AgentExecutionTrace from "./AgentExecutionTrace";

vi.mock("../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: { ...original.api, execution: vi.fn() },
  };
});

const mockExecution = vi.mocked(api.execution);

const fixture = {
  run_id: "internal-1",
  api_run_id: "api-1",
  mode: "live",
  generated_at: "2026-12-26T10:00:00Z",
  truncated: false,
  job_status: "running",
  summary: {
    event_count: 3,
    agent_operations: 1,
    agent_attempts: 2,
    successful_agents: 1,
    failed_agents: 0,
    running_agents: 0,
    tool_calls: 1,
    failed_tool_calls: 0,
    retries: 1,
    handoffs: 1,
    stage_failures: 0,
    agent_duration_ms: 1200,
    tool_duration_ms: 24,
  },
  agents: [{
    operation_id: "op-agent-1", name: "intake", status: "success",
    attempts: 2, retries: 1, failures: 1, duration_ms: 1200,
  }],
  tools: [{
    operation_id: "op-tool-1", name: "get_evidence", status: "success",
    attempts: 0, retries: 0, failures: 0, duration_ms: 24,
  }],
  stages: [{
    operation_id: "op-stage-1", name: "ingestion", status: "success",
    attempts: 0, retries: 0, failures: 0, duration_ms: 100,
  }],
  events: [{
    event_id: "e-1", timestamp: "2026-12-26T10:00:00Z", timestamp_ns: 1,
    event_type: "agent_completed", actor_type: "agent", actor: "intake",
    operation_id: "op-agent-1", status: "success", duration_ms: 1200,
    details: { attempt: 2 },
  }],
};

describe("AgentExecutionTrace", () => {
  beforeEach(() => {
    mockExecution.mockReset().mockResolvedValue(fixture as any);
  });

  it("loads actual run metrics and agent operations", async () => {
    render(<AgentExecutionTrace runId="api-1" status={{
      api_run_id: "api-1", run_id: "internal-1", finished: true,
    }} />);

    expect(await screen.findByText(/EXECUTION OBSERVATORY/i)).toBeTruthy();
    expect(await screen.findByText("Agent operations")).toBeTruthy();
    await userEvent.click(screen.getByRole("tab", { name: "Tools" }));
    expect(screen.getByText("Get Evidence")).toBeTruthy();
  });

  it("switches to the chronological event timeline", async () => {
    const user = userEvent.setup();
    render(<AgentExecutionTrace runId="api-1" status={{
      api_run_id: "api-1", run_id: "internal-1", finished: true,
    }} />);

    await user.click(await screen.findByRole("tab", { name: "Event timeline" }));
    await waitFor(() => expect(screen.getByText("Agent Completed")).toBeTruthy());
  });

  it("filters operations and events down to failures, retries and incomplete work", async () => {
    const user = userEvent.setup();
    mockExecution.mockResolvedValue({
      ...fixture,
      agents: [
        { operation_id: "op-ok", name: "intake", status: "success",
          attempts: 1, retries: 0, failures: 0, duration_ms: 10 },
        { operation_id: "op-bad", name: "reviewer", status: "failed",
          attempts: 2, retries: 1, failures: 1, error_code: "timeout",
          duration_ms: 20 },
        { operation_id: "op-skip", name: "coverage", status: "skipped",
          attempts: 0, retries: 0, failures: 0, duration_ms: null },
      ],
      events: [
        { event_id: "e-ok", timestamp: "2026-12-26T10:00:00Z", timestamp_ns: 1,
          event_type: "agent_completed", actor_type: "agent", actor: "intake",
          operation_id: "op-ok", status: "success" },
        { event_id: "e-bad", timestamp: "2026-12-26T10:00:01Z", timestamp_ns: 2,
          event_type: "agent_failed", actor_type: "agent", actor: "reviewer",
          operation_id: "op-bad", status: "failed", error_code: "timeout" },
      ],
    } as any);
    render(<AgentExecutionTrace runId="api-1" status={{
      api_run_id: "api-1", run_id: "internal-1", finished: true,
    }} />);

    await screen.findByText(/EXECUTION OBSERVATORY/i);
    await user.click(screen.getByRole("tab", { name: "Agents" }));
    await user.click(screen.getByRole("button", { name: "Failures" }));
    expect(screen.getByText("Reviewer")).toBeTruthy();
    expect(screen.queryByText("Intake")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Retries" }));
    expect(screen.getByText("Reviewer")).toBeTruthy();
    expect(screen.queryByText("Coverage")).toBeNull();

    await user.click(screen.getByRole("button", { name: "Incomplete" }));
    expect(screen.getByText("Coverage")).toBeTruthy();
    expect(screen.queryByText("Intake")).toBeNull();
  });
});
