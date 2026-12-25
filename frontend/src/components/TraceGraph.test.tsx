import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import TraceGraph from "./TraceGraph";
import type { TraceData } from "../api/client";

const trace: TraceData = {
  run_id: "run-1",
  project: "p1",
  manifest_sha256: "abc",
  nodes: [
    { id: "claim-1", kind: "claim", label: "Bat roost present" },
    { id: "obs-1", kind: "observation", label: "Roost emergence" },
    { id: "file-1", kind: "file", label: "survey.pdf" },
  ],
  links: [
    { from: "claim-1", to: "obs-1", rel: "verdict_cites_for" },
    { from: "obs-1", to: "file-1", rel: "stored_in" },
  ],
  dangling: [
    { from: "claim-1", ref: "OBS-99", rel: "reasoning_mentions" },
  ],
  stats: {},
};

describe("TraceGraph", () => {
  it("renders nodes and marks the selected one", () => {
    render(<TraceGraph trace={trace} selectedId="obs-1"
                      setSelectedId={() => {}} />);
    expect(screen.getByLabelText("claim: Bat roost present"))
      .toBeInTheDocument();
    expect(screen.getByLabelText("observation: Roost emergence"))
      .toBeInTheDocument();
    expect(document.querySelector("g.trace-node.active")).not.toBeNull();
  });

  it("shows a ghost node for dangling references", () => {
    render(<TraceGraph trace={trace} selectedId="" setSelectedId={() => {}} />);
    expect(screen.getByText(/unresolved references/)).toBeInTheDocument();
    expect(document.querySelector("g.trace-node.ghost")).not.toBeNull();
  });

  it("selects a node on click", async () => {
    const setSelectedId = vi.fn();
    render(<TraceGraph trace={trace} selectedId="" setSelectedId={setSelectedId} />);
    await userEvent.click(
      screen.getByLabelText("claim: Bat roost present"));
    expect(setSelectedId).toHaveBeenCalledWith("claim-1");
  });
});
