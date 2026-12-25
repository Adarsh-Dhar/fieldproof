import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import MetricCard from "./MetricCard";

describe("MetricCard", () => {
  it("renders label and value", () => {
    render(<MetricCard label="Projects" value={3} onClick={() => {}} />);
    expect(screen.getByText("Projects")).toBeInTheDocument();
    expect(screen.getByText("3")).toBeInTheDocument();
  });

  it("calls onClick when activated", async () => {
    const onClick = vi.fn();
    render(<MetricCard label="Findings" value={7} onClick={onClick} />);
    await userEvent.click(screen.getByRole("button", { name: /Findings/ }));
    expect(onClick).toHaveBeenCalledTimes(1);
  });

  it("renders an optional hint", () => {
    render(<MetricCard label="Open" value={2} hint="needs review"
                       onClick={() => {}} />);
    expect(screen.getByText("needs review")).toBeInTheDocument();
  });
});
