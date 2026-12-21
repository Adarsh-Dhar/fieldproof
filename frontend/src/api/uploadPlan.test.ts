import { describe, it, expect } from "vitest";
import {
  planSelection, MAX_FILES_PER_BATCH, MAX_BATCH_BYTES,
  type PickedFile,
} from "../api/uploadPlan";

const f = (relPath: string, size = 100): PickedFile => ({
  name: relPath.split("/").pop()!, relPath, size,
});

describe("planSelection — repository / wrong-folder detection", () => {
  it("blocks a 19,847-file repository selection before any upload", () => {
    const files = Array.from({ length: 19847 }, (_, i) =>
      f(`src/module${i}.py`));
    const plan = planSelection(files, "photos");
    expect(plan.fatal.length).toBeGreaterThan(0);
    expect(plan.accepted).toHaveLength(0);
    expect(plan.fatal.join(" ")).toContain("19,847");
  });

  it("detects repository directories and rejects their contents", () => {
    const plan = planSelection([
      f("photos/ok.jpg"),
      f("node_modules/pkg/index.js"),
      f(".git/config"),
      f(".venv/lib/python3/site.py"),
      f("runs/audit1/report.md"),
      f("__pycache__/x.pyc"),
    ], "photos");
    expect(plan.systemDirs).toEqual(
      expect.arrayContaining(["node_modules", ".git", ".venv", "runs",
                              "__pycache__"]));
    expect(plan.fatal.join(" ")).toContain("repository/system directories");
    expect(plan.accepted.map((a) => a.relPath)).toEqual(["photos/ok.jpg"]);
  });

  it("rejects hidden files and dot-directories", () => {
    const plan = planSelection([
      f(".env"), f("config/.hidden/data.json"), f("ok.png"),
    ], "evidence");
    expect(plan.accepted.map((a) => a.relPath)).toEqual(["ok.png"]);
    expect(plan.rejected).toHaveLength(2);
  });

  it("flags repo/config files even when extensions are allowed", () => {
    const plan = planSelection([
      f("requirements.txt"), f("gemini_results.json"),
      f("package.json"), f("survey.pdf"),
    ], "evidence");
    expect(plan.looksLikeRepo).toBe(true);
    expect(plan.warnings.length).toBeGreaterThan(0);
    expect(plan.accepted.map((a) => a.relPath)).toEqual(["survey.pdf"]);
  });

  it("accepts document-style filenames as evidence", () => {
    const plan = planSelection([
      f("README.md"), f("CHANGELOG.md"), f("LICENSE.txt"),
      f("survey.pdf"),
    ], "evidence");
    expect(plan.looksLikeRepo).toBe(false);
    expect(plan.accepted).toHaveLength(4);
    expect(plan.rejected).toHaveLength(0);
  });
});

describe("planSelection — mode rules", () => {
  it("photos mode accepts only image extensions", () => {
    const plan = planSelection([
      f("a.jpg"), f("b.JPEG"), f("c.png"), f("d.heic"), f("e.tif"),
      f("f.tiff"), f("g.pdf"), f("h.md"), f("i.py"), f("j.db"),
    ], "photos");
    expect(plan.accepted).toHaveLength(6);
    expect(plan.rejected).toHaveLength(4);
    expect(plan.rejected.find((r) => r.path === "g.pdf")!.reason)
      .toContain("Not a photograph");
  });

  it("evidence mode accepts documents, data and images", () => {
    const plan = planSelection([
      f("report.pdf"), f("notes.md"), f("obs.csv"), f("sites.geojson"),
      f("meta.json"), f("photo.png"), f("code.py"),
    ], "evidence");
    expect(plan.accepted).toHaveLength(6);
    expect(plan.rejected.map((r) => r.path)).toEqual(["code.py"]);
  });
});

describe("planSelection — batch limits", () => {
  it("enforces the 100-file batch limit", () => {
    const files = Array.from({ length: MAX_FILES_PER_BATCH + 1 }, (_, i) =>
      f(`p${i}.png`));
    const plan = planSelection(files, "photos");
    expect(plan.fatal.join(" ")).toContain("batch limit");
  });

  it("enforces the 250 MB batch size limit", () => {
    const big = MAX_BATCH_BYTES / 1024 / 1024; // ~250 MB in "KB-ish" units
    const plan = planSelection([
      f("huge1.png", MAX_BATCH_BYTES), f("huge2.png", 1),
    ], "photos");
    expect(plan.fatal.join(" ")).toContain("batch limit");
    void big;
  });

  it("a clean photos folder produces no fatal errors", () => {
    const plan = planSelection(
      Array.from({ length: 10 }, (_, i) => f(`photos/s${i}.jpg`)),
      "photos");
    expect(plan.fatal).toEqual([]);
    expect(plan.accepted).toHaveLength(10);
  });
});
