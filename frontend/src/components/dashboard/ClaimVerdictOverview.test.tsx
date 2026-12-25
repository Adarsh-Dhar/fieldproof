import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import ClaimVerdictOverview from "./ClaimVerdictOverview";

describe("ClaimVerdictOverview", () => {
  it("shows the empty state when nothing is counted", () => {
    render(<ClaimVerdictOverview counts={{}} />);
    expect(screen.getByText(/No claims assessed yet/)).toBeInTheDocument();
  });

  it("renders every verdict with its count", () => {
    render(<ClaimVerdictOverview counts={{
      supported: 4, contradicted: 1, cannot_assess: 2,
    }} />);
    expect(screen.getByText("Supported")).toBeInTheDocument();
    expect(screen.getByText("Contradicted")).toBeInTheDocument();
    expect(screen.getByText("Cannot assess")).toBeInTheDocument();
    expect(screen.getByLabelText(/Open Supported claims: 4/))
      .toBeInTheDocument();
  });

  it("reports the clicked verdict to onSelect", async () => {
    const onSelect = vi.fn();
    render(<ClaimVerdictOverview
      counts={{ supported: 3, not_supported: 2 }}
      onSelect={onSelect} />);
    await userEvent.click(
      screen.getByLabelText(/Open Not supported claims: 2/));
    expect(onSelect).toHaveBeenCalledWith("not_supported");
  });
});
