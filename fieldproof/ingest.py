"""Read a project folder into evidence records. Pure code, no model."""
import hashlib
import json
from pathlib import Path

import pandas as pd

from . import config, store

OBS_COLS = {"id", "survey_id", "species", "datetime", "lat", "lon", "uncertainty_m", "photo"}
EVENT_COLS = {"id", "date", "start", "duration_min", "method", "equipment", "surveyor",
              "temp_c", "wind_ms", "rain_mm"}


def project_dir(name: str) -> Path:
    path = (config.PROJECTS / name.strip()).resolve()
    if config.PROJECTS not in path.parents or not path.is_dir():
        raise ValueError(f"No project '{name}' inside {config.PROJECTS}")
    return path


def read_pages(path: Path) -> list[str]:
    if path.suffix == ".pdf":
        import pymupdf
        return [p.get_text() for p in pymupdf.open(path)]
    if path.suffix == ".docx":
        import docx
        d = docx.Document(path)
        text = [p.text for p in d.paragraphs]
        text += [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows]
        return ["\n".join(text)]
    # Markdown or text: form feed or a line '---' separates pages
    return path.read_text(encoding="utf-8").replace("\f", "\n---\n").split("\n---\n")


def read_table(path: Path, required: set) -> list[dict]:
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    if missing := required - set(df.columns):
        raise ValueError(f"{path.name} is missing columns: {sorted(missing)}")
    return df.to_dict("records")


def ingest(run: str, name: str) -> dict:
    d = project_dir(name)
    meta = json.loads((d / "project.json").read_text())
    report = next(p for p in sorted(d.glob("report.*")))
    for i, text in enumerate(read_pages(report), 1):
        store.put(run, "evidence", f"DOC-p{i}", {"kind": "page", "page": i, "text": text})
    seen = set()
    for kind, file, cols in (("observation", "observations.csv", OBS_COLS),
                             ("survey", "surveys.csv", EVENT_COLS)):
        for row in read_table(d / file, cols):
            key = row["id"]
            if not key or key in seen:
                key = f"{key or kind}#dup{len(seen)}"
                row["duplicate_id"] = True
            seen.add(key)
            store.put(run, "evidence", key, {**row, "id": key, "kind": kind})
    geo = {f.stem: json.loads(f.read_text()) for f in d.glob("*.geojson")}
    meta["photos"] = sorted(p.name for p in (d / "photos").glob("*"))
    meta["files"] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()[:12]
                     for p in sorted(d.rglob("*")) if p.is_file()}
    store.put(run, "meta", "project", {**meta, "folder": name.strip()})
    store.put(run, "meta", "geo", geo)
    return meta


def records(run: str, kind: str) -> list[dict]:
    return [e for e in store.all_(run, "evidence").values() if e["kind"] == kind]
