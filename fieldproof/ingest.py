"""Read a project folder into evidence records. Pure code, no model.

Every source row/page becomes a provenance-bearing evidence record:
internal id, original source id, source file, row/page locator and the full
SHA-256 of the file it came from. Observation and survey IDs live in separate
namespaces so a reused ID in one file cannot overwrite the other.
"""
import hashlib
import json
import mimetypes
from pathlib import Path

import pandas as pd

from . import config, store

OBS_REQUIRED = {"id", "survey_id", "species", "datetime"}
SURVEY_REQUIRED = {"id", "survey_date"}
REPORT_SUFFIXES = {".pdf", ".docx", ".md", ".txt"}
GEO_SUFFIX = ".geojson"


def project_dir(name: str) -> Path:
    path = (config.PROJECTS / name.strip()).resolve()
    if config.PROJECTS not in path.parents or not path.is_dir():
        raise ValueError(f"No project '{name}' inside {config.PROJECTS}")
    return path


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _pages_pdf(path: Path, sha: str) -> list[dict]:
    import pymupdf
    doc = pymupdf.open(path)
    pages = [{"text": p.get_text(), "locator": f"page {i + 1}"} for i, p in enumerate(doc)]
    textless = bool(pages) and all(not p["text"].strip() for p in pages)
    return [{**p, "kind": "pdf_page", "unreadable": textless} for p in pages]


def _pages_docx(path: Path, sha: str) -> list[dict]:
    import docx
    d = docx.Document(path)
    blocks = []
    for i, p in enumerate(d.paragraphs):
        if p.text.strip():
            style = (p.style.name or "").lower() if p.style else ""
            kind = "heading" if style.startswith("heading") or style == "title" else "paragraph"
            blocks.append({"text": p.text, "locator": f"{kind} {i + 1}", "kind": kind})
    for ti, t in enumerate(d.tables):
        for ri, r in enumerate(t.rows):
            cells = [c.text for c in r.cells]
            if any(cells):
                blocks.append({"text": " | ".join(cells),
                               "locator": f"table {ti + 1} row {ri + 1}", "kind": "table"})
    return [{**b, "unreadable": False} for b in blocks]


def read_pages(path: Path) -> list[dict]:
    """Return [{text, locator, kind, unreadable}] preserving document structure."""
    sha = _sha256(path)
    if path.suffix == ".pdf":
        return _pages_pdf(path, sha)
    if path.suffix == ".docx":
        return _pages_docx(path, sha)
    # Markdown or text: form feed or a line '---' separates pages
    text = path.read_text(encoding="utf-8").replace("\f", "\n---\n")
    return [{"text": s, "locator": f"section {i + 1}", "kind": "text_section",
             "unreadable": False}
            for i, s in enumerate(text.split("\n---\n"))]


def read_table(path: Path, required: set) -> list[dict]:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if missing := required - set(df.columns):
        raise ValueError(f"{path.name} is missing columns: {sorted(missing)}")
    return df.to_dict("records")


def _pick_report(d: Path, meta: dict) -> Path:
    if meta.get("report_file"):
        p = (d / meta["report_file"]).resolve()
        if d not in p.parents or p.suffix.lower() not in REPORT_SUFFIXES or not p.is_file():
            raise ValueError(f"project.json report_file {meta['report_file']!r} is not a "
                             f"usable report inside the project")
        return p
    candidates = sorted(p for p in d.iterdir()
                        if p.is_file() and p.suffix.lower() in REPORT_SUFFIXES
                        and p.name.lower().startswith("report"))
    if not candidates:
        raise ValueError("No report file found. Expected report.pdf, report.docx, "
                         "report.md or report.txt.")
    if len(candidates) > 1:
        raise ValueError("Ambiguous report files: "
                         + ", ".join(p.name for p in candidates)
                         + ". Set \"report_file\" in project.json to choose one.")
    return candidates[0]


def _store_rows(run: str, kind: str, file: str, sha: str, rows: list[dict]) -> list[str]:
    """Store each CSV row under its own namespace; preserve and flag duplicate IDs.

    `source_id` always holds the ORIGINAL identifier from the file (empty when
    the record had none); `generated_id` records that the internal id was
    synthesised so integrity checks can flag the missing original ID.
    """
    used, warnings = set(), []
    for n, row in enumerate(rows, start=2):  # row 1 is the header
        source_id = (row.get("id") or "").strip()
        internal = source_id or f"{kind}-{n}"
        duplicate = internal in used
        if duplicate:
            internal = f"{internal}~{n}"
            warnings.append(f"{file} row {n}: duplicate id {source_id!r} kept as {internal}")
        used.add(internal)
        store.put(run, kind, internal, {
            **row, "id": internal, "source_id": source_id,
            "generated_id": not bool(source_id), "duplicate_id": duplicate,
            "kind": kind, "source_file": file, "source_row": n,
            "file_sha256": sha})
    return warnings


SUPPORTED_SCOPE = {"jurisdiction": "England", "survey_type": "NBW",
                   "timezone": "Europe/London"}


def _validate_project(meta: dict) -> None:
    """Reject projects outside the supported audit scope before processing."""
    for key, want in SUPPORTED_SCOPE.items():
        got = str(meta.get(key, want)).strip()
        if got != want:
            raise ValueError(f"Unsupported {key} {got!r}: FieldProof audits "
                             f"{want} projects only")
    try:
        lat, lon = float(meta["lat"]), float(meta["lon"])
    except (KeyError, TypeError, ValueError):
        raise ValueError("project.json needs numeric 'lat' and 'lon'")
    if not (-90 <= lat <= 90) or not (-180 <= lon <= 180):
        raise ValueError(f"project.json coordinates out of range: {lat}, {lon}")


def ingest(run: str, name: str) -> dict:
    d = project_dir(name)
    if not (d / "project.json").is_file():
        raise ValueError(f"{d.name}: missing required file project.json")
    meta = json.loads((d / "project.json").read_text())
    _validate_project(meta)
    for required in ("observations.csv", "surveys.csv"):
        if not (d / required).is_file():
            raise ValueError(f"{d.name}: missing required file {required}")

    warnings = []
    files = {}
    for p in sorted(d.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(d).as_posix()
        if p.is_symlink():
            warnings.append(f"skipped symlink {rel}")
            continue
        if p.stat().st_size > config.MAX_FILE_BYTES:
            warnings.append(f"skipped oversized file {rel}")
            continue
        sha = _sha256(p)
        files[rel] = {"sha256": sha, "bytes": p.stat().st_size,
                      "type": p.suffix.lower() or mimetypes.guess_type(rel)[0] or "file"}

    # Report -> page/block evidence
    report = _pick_report(d, meta)
    report_sha = files[report.relative_to(d).as_posix()]["sha256"]
    pages = read_pages(report)
    textless = all(p.get("unreadable") for p in pages) if pages else True
    for i, p in enumerate(pages, 1):
        store.put(run, "page", f"DOC-p{i}", {
            "kind": "page", "page": i, "locator": p["locator"], "doc_kind": p["kind"],
            "text": p["text"], "unreadable": p.get("unreadable", False),
            "source_file": report.name, "file_sha256": report_sha})
    meta["report_readable"] = not textless

    # Tabular evidence, one namespace per record kind
    for kind, file, cols in (("observation", "observations.csv", OBS_REQUIRED),
                             ("survey", "surveys.csv", SURVEY_REQUIRED)):
        sha = files[file]["sha256"]
        warnings += _store_rows(run, kind, file, sha, read_table(d / file, cols))

    # GeoJSON: traceable evidence records plus the parsed features checks need
    geo = {}
    for f in sorted(d.glob(f"*{GEO_SUFFIX}")):
        rel = f.relative_to(d).as_posix()
        try:
            data = json.loads(f.read_text())
        except ValueError as e:
            warnings.append(f"{rel}: unreadable GeoJSON ({e})")
            continue
        geo[f.stem] = data
        feats = data.get("features") if isinstance(data, dict) else None
        store.put(run, "evidence", f"GEO-{f.stem}", {
            "kind": "geojson", "file": rel, "file_sha256": files[rel]["sha256"],
            "feature_count": len(feats) if isinstance(feats, list) else 0,
            "locator": rel})

    photos_dir = d / "photos"
    meta["photos"] = sorted(p.relative_to(d).as_posix()
                            for p in photos_dir.rglob("*")
                            if p.is_file() and not p.is_symlink()) if photos_dir.is_dir() else []

    meta["files"] = files
    meta["ingest_warnings"] = warnings
    store.put(run, "meta", "project", {**meta, "folder": name.strip()})
    store.put(run, "meta", "geo", geo)
    store.put(run, "meta", "ingestion",
              {"files": len(files), "pages": len(pages), "warnings": warnings,
               "report_readable": meta["report_readable"]})
    return meta


def records(run: str, kind: str) -> list[dict]:
    return list(store.all_(run, kind).values())
