// Preflight validation for evidence uploads. Pure functions — no DOM, no
// network — so the whole selection pipeline is unit-testable.

export type UploadMode = "evidence" | "photos";

export const IMAGE_EXTS = new Set([".jpg", ".jpeg", ".png", ".heic",
  ".tif", ".tiff"]);
export const EVIDENCE_EXTS = new Set([".pdf", ".docx", ".md", ".txt",
  ".csv", ".geojson", ".json"]);

export const MAX_FILES_PER_BATCH = 100;
export const MAX_BATCH_BYTES = 250 * 1024 * 1024; // 250 MB
export const MIN_UPLOAD_GAP_MS = 600;

// Directories that indicate a source repository or runtime tree was selected
// instead of a photos/evidence folder.
export const SYSTEM_DIRS = new Set([
  ".git", ".svn", ".hg", ".venv", "venv", "node_modules", "__pycache__",
  ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build",
  ".next", ".nuxt", "target", ".idea", ".vscode", "runs",
]);

// Files that are almost never survey evidence — repository manifests,
// lockfiles, build configs and secrets. Document-style names (README,
// LICENSE, CHANGELOG, …) are NOT listed here: they are legitimate
// evidence documents and are accepted in evidence mode.
const REPO_FILE_NAMES = new Set([
  "package.json", "package-lock.json", "yarn.lock", "pnpm-lock.yaml",
  "requirements.txt", "pyproject.toml", "setup.py", "setup.cfg",
  "dockerfile", "makefile", "gemfile", "cargo.toml", "go.mod",
  "tsconfig.json", "vite.config.ts", "vite.config.js", ".env",
  "gemini_results.json",
]);
const REPO_FILE_SUFFIXES = new Set([
  ".py", ".ts", ".tsx", ".js", ".jsx", ".java", ".go", ".rs", ".rb",
  ".php", ".c", ".h", ".cpp", ".hpp", ".cs", ".swift", ".kt",
  ".sh", ".bash", ".zsh", ".sql", ".db", ".sqlite", ".sqlite3",
  ".yml", ".yaml", ".toml", ".ini", ".cfg", ".lock", ".class",
  ".pyc", ".log", ".exe", ".dll", ".so", ".dylib", ".o", ".a",
]);

export interface PickedFile {
  name: string;
  /** Path relative to the picked folder root (webkitRelativePath) or name. */
  relPath: string;
  size: number;
  /** Browser File object — present only in the UI layer, never in tests. */
  file?: File;
}

export interface RejectedFile {
  path: string;
  reason: string;
}

export interface SelectionPlan {
  mode: UploadMode;
  accepted: PickedFile[];
  rejected: RejectedFile[];
  totalBytes: number;
  /** Directory names from SYSTEM_DIRS found in the selection. */
  systemDirs: string[];
  /** True when repo/config files were detected — likely wrong folder. */
  looksLikeRepo: boolean;
  /** Hard blockers: nothing should be uploaded. */
  fatal: string[];
  warnings: string[];
}

function extOf(path: string): string {
  const base = path.split("/").pop() ?? path;
  const dot = base.lastIndexOf(".");
  return dot > 0 ? base.slice(dot).toLowerCase() : "";
}

export function planSelection(
  files: PickedFile[],
  mode: UploadMode,
  maxFiles = MAX_FILES_PER_BATCH,
  maxBytes = MAX_BATCH_BYTES,
): SelectionPlan {
  const accepted: PickedFile[] = [];
  const rejected: RejectedFile[] = [];
  const systemDirs = new Set<string>();
  let looksLikeRepo = false;
  let totalBytes = 0;

  for (const f of files) {
    const rel = f.relPath || f.name;
    const parts = rel.split("/").filter(Boolean);
    const leaf = parts[parts.length - 1] ?? rel;
    const ext = extOf(leaf);
    const lowerLeaf = leaf.toLowerCase();

    const dirHit = parts.slice(0, -1).find((p) => SYSTEM_DIRS.has(p.toLowerCase()));
    if (dirHit) {
      systemDirs.add(dirHit);
      rejected.push({ path: rel, reason: `Inside system directory '${dirHit}/'` });
      continue;
    }
    if (parts.some((p) => p.startsWith("."))) {
      rejected.push({ path: rel, reason: "Hidden file or dot-directory" });
      continue;
    }
    if (mode === "photos" && !IMAGE_EXTS.has(ext)) {
      rejected.push({
        path: rel,
        reason: ext
          ? `Not a photograph (${ext}). Photos mode accepts JPG, JPEG, PNG, HEIC, TIF, TIFF.`
          : "Not a photograph (no extension).",
      });
      continue;
    }
    if (mode === "evidence" && !IMAGE_EXTS.has(ext) && !EVIDENCE_EXTS.has(ext)) {
      rejected.push({
        path: rel,
        reason: `Unsupported file type${ext ? ` ${ext}` : ""}. Evidence accepts PDF, DOCX, MD, TXT, CSV, GeoJSON, JSON and photographs.`,
      });
      continue;
    }
    if (lowerLeaf === "project.json" || REPO_FILE_NAMES.has(lowerLeaf)) {
      looksLikeRepo = true;
      rejected.push({ path: rel, reason: "Repository/config file, not survey evidence" });
      continue;
    }
    if (REPO_FILE_SUFFIXES.has(ext) && mode === "photos") {
      looksLikeRepo = true;
      rejected.push({ path: rel, reason: "Source-code file, not a photograph" });
      continue;
    }
    accepted.push(f);
    totalBytes += f.size;
  }

  const fatal: string[] = [];
  const warnings: string[] = [];

  if (files.length > maxFiles) {
    fatal.push(
      `You selected ${files.length.toLocaleString()} files, over the ` +
      `${maxFiles}-file batch limit. Select a smaller folder (e.g. only the ` +
      `photos directory) or upload in batches.`,
    );
  }
  if (totalBytes > maxBytes) {
    fatal.push(
      `Selected files total ${(totalBytes / 1024 / 1024).toFixed(0)} MB, ` +
      `over the 250 MB batch limit.`,
    );
  }
  if (systemDirs.size > 0) {
    fatal.push(
      `The selection contains repository/system directories ` +
      `(${[...systemDirs].sort().join(", ")}). Select only your survey ` +
      `photos or evidence folder.`,
    );
  }
  if (looksLikeRepo) {
    warnings.push(
      "The selection appears to contain source code or project files. " +
      "FieldProof evidence folders should contain only survey documents " +
      "and photographs.",
    );
  }
  if (accepted.length === 0 && files.length > 0) {
    fatal.push("None of the selected files are valid for this upload mode.");
  }

  return { mode, accepted, rejected, totalBytes, systemDirs: [...systemDirs],
           looksLikeRepo, fatal, warnings };
}
