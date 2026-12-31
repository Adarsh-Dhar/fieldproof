import { describe, it, expect, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import Sidebar from "./Sidebar";

function renderSidebar(route = "/") {
  return render(
    <MemoryRouter initialEntries={[route]}>
      <Sidebar open={false} onClose={vi.fn()} />
    </MemoryRouter>);
}

describe("Sidebar", () => {
  it("renders the global navigation links", () => {
    renderSidebar();
    for (const label of ["Overview", "Projects", "My Work",
                         "Reports", "Biodiversity", "Settings"]) {
      expect(screen.getByRole("link", { name: new RegExp(label) }))
        .toBeInTheDocument();
    }
    expect(screen.getByRole("link", { name: /New project/ }))
      .toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Guided demo/ }))
      .not.toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Presenter mode/ }))
      .not.toBeInTheDocument();
  });

  it("marks the active route", () => {
    renderSidebar("/projects");
    const projects = screen.getByRole("link", { name: /Projects/ });
    expect(projects.className).toContain("active");
    const overview = screen.getByRole("link", { name: /Overview/ });
    expect(overview.className).not.toContain("active");
  });

  it("marks Overview active only on the index route", () => {
    renderSidebar("/work");
    expect(screen.getByRole("link", { name: /My Work/ }).className)
      .toContain("active");
    expect(screen.getByRole("link", { name: /Overview/ }).className)
      .not.toContain("active");
  });

  it("collapses and expands via the toggle", async () => {
    localStorage.clear();
    renderSidebar();
    const aside = document.querySelector(".sidebar")!;
    expect(aside.className).not.toContain("collapsed");
    await userEvent.click(
      screen.getByRole("button", { name: "Collapse sidebar" }));
    expect(document.querySelector(".sidebar")!.className)
      .toContain("collapsed");
    expect(localStorage.getItem("fp_sidebar_collapsed")).toBe("1");
  });
});
