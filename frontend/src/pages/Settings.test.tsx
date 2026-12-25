import { describe, it, expect } from "vitest";
import { render, screen } from "@testing-library/react";
import { CredentialDetails } from "./Settings";

describe("CredentialDetails", () => {
  it("renders a plain string", () => {
    render(<CredentialDetails details="CIEEM full member" />);
    expect(screen.getByText("CIEEM full member")).toBeInTheDocument();
  });

  it("renders an object as labelled fields", () => {
    render(<CredentialDetails details={{
      professional_body: "CIEEM", membership_level: "Member",
      registration_reference: "ABC123",
    }} />);
    expect(screen.getByText("Professional body")).toBeInTheDocument();
    expect(screen.getByText("CIEEM")).toBeInTheDocument();
    expect(screen.getByText("Membership level")).toBeInTheDocument();
    expect(screen.getByText("Member")).toBeInTheDocument();
    expect(screen.getByText("Registration reference")).toBeInTheDocument();
    expect(screen.getByText("ABC123")).toBeInTheDocument();
  });

  it("renders arrays as lists", () => {
    render(<CredentialDetails details={["CIEEM", "RTPI"]} />);
    expect(screen.getByText("CIEEM")).toBeInTheDocument();
    expect(screen.getByText("RTPI")).toBeInTheDocument();
  });

  it("handles missing and empty values safely", () => {
    const { container } = render(<CredentialDetails details={null} />);
    expect(container.textContent).toContain("No details recorded");
    const empty = render(<CredentialDetails details={{}} />);
    expect(empty.container.textContent).toContain("No details recorded");
  });

  it("renders nested structures as JSON without crashing", () => {
    render(<CredentialDetails details={{
      body: "CIEEM",
      history: [{ year: 2020, role: "member" }],
    }} />);
    expect(screen.getByText("Body")).toBeInTheDocument();
    expect(screen.getByText(/year/)).toBeInTheDocument();
  });
});
