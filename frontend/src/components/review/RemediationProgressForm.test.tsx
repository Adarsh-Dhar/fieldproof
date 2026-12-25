import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import RemediationProgressForm from "./RemediationProgressForm";
import type { ActionItem } from "../../api/client";

const updateMock = vi.hoisted(() => vi.fn());

vi.mock("../../api/client", async (importOriginal) => {
  const original = await importOriginal<typeof import("../../api/client")>();
  return {
    ...original,
    api: { ...original.api, updateActionStatus: updateMock },
  };
});

const action: ActionItem = {
  finding_id: "F-1", type: "additional_survey", priority: "high",
  description: "Run a follow-up survey.", status: "proposed",
};

describe("RemediationProgressForm", () => {
  beforeEach(() => {
    updateMock.mockReset().mockResolvedValue({ event: {} });
  });

  it("submits progress with acknowledgement and evidence ids", async () => {
    const onSaved = vi.fn();
    render(<RemediationProgressForm runId="run-1" action={action}
                                    onSaved={onSaved} />);
    await userEvent.selectOptions(
      screen.getByLabelText(/Progress/), "awaiting_reaudit");
    await userEvent.type(
      screen.getByLabelText(/Reviewer name/), "Sam Ecologist");
    await userEvent.type(
      screen.getByLabelText(/Notes/),
      "Replacement detector fitted and survey booked.");
    await userEvent.type(
      screen.getByLabelText(/Supporting evidence IDs/), "EV-1, EV-2");
    await userEvent.click(screen.getByRole("checkbox"));
    await userEvent.click(
      screen.getByRole("button", { name: /Record remediation progress/ }));
    await waitFor(() => expect(updateMock).toHaveBeenCalledTimes(1));
    expect(updateMock).toHaveBeenCalledWith("run-1", "F-1", {
      status: "awaiting_reaudit",
      reviewer: "Sam Ecologist",
      note: "Replacement detector fitted and survey booked.",
      evidence_ids: ["EV-1", "EV-2"],
      acknowledge: true,
    });
    await waitFor(() => expect(onSaved).toHaveBeenCalled());
  });

  it("shows the latest recorded tracking status", () => {
    render(<RemediationProgressForm runId="run-1"
      action={{ ...action, tracking_status: "in_progress",
                tracking_reviewer: "Sam Ecologist",
                tracking_timestamp: "2026-01-01T00:00:00Z",
                tracking_note: "work started",
                tracking_evidence_ids: ["EV-9"] }}
      onSaved={() => {}} />);
    const badges = [...document.querySelectorAll(".badge")]
      .map((b) => b.textContent ?? "");
    expect(badges.some((t) => /in progress/i.test(t))).toBe(true);
    expect(screen.getByText(/Sam Ecologist/)).toBeInTheDocument();
    expect(screen.getByText(/EV-9/)).toBeInTheDocument();
  });

  it("requires acknowledgement before submitting", async () => {
    render(<RemediationProgressForm runId="run-1" action={action}
                                    onSaved={() => {}} />);
    await userEvent.type(
      screen.getByLabelText(/Reviewer name/), "Sam Ecologist");
    await userEvent.type(
      screen.getByLabelText(/Notes/), "Enough characters here.");
    await userEvent.click(
      screen.getByRole("button", { name: /Record remediation progress/ }));
    expect(updateMock).not.toHaveBeenCalled();
    expect(screen.getByText(/Acknowledge/)).toBeInTheDocument();
  });
});
