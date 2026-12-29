"""Read a project folder into evidence records. Pure code, no model.

Every source row/page becomes a provenance-bearing evidence record:
internal id, original source id, source file, row/page locator and the full
SHA-256 of the file it came from. Observation and survey IDs live in separate
namespaces so a reused ID in one file cannot overwrite the other.
"""
import hashlib
import json
import math
import mimetypes
import os
import re
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from zoneinfo import ZoneInfo

import pandas as pd

from . import config, store

OBS_REQUIRED = {"id", "survey_id", "species", "datetime"}
SURVEY_REQUIRED = {"id", "survey_date"}
REPORT_SUFFIXES = {".pdf", ".docx", ".md", ".txt"}
# Preferred report format when several candidates exist.
REPORT_SUFFIX_RANK = {".pdf": 0, ".docx": 1, ".md": 2, ".txt": 3}

# Accepted CSV header aliases, mapped to the canonical field names the
# checks consume. The first alias present in the file wins, so the
# canonical name itself is always listed first.
COLUMN_ALIASES = {
    "observation": {
        "id": ("id", "observation_id", "obs_id", "record_id"),
        "survey_id": ("survey_id", "survey", "survey_ref"),
        "species": ("species", "taxon", "species_name", "scientific_name"),
        "datetime": ("datetime", "timestamp", "observed_at",
                     "observation_datetime"),
        "lat": ("lat", "latitude"),
        "lon": ("lon", "longitude", "lng"),
        "uncertainty_m": ("uncertainty_m", "uncertainty", "accuracy_m",
                          "location_uncertainty_m", "coordinate_uncertainty_m",
                          "gps_accuracy_m"),
    },
    "survey": {
        "id": ("id", "survey_id", "survey_ref", "record_id"),
        "survey_date": ("survey_date", "date", "survey_day"),
        "walk_start": ("walk_start", "start_time", "walk_start_time"),
        "walk_end": ("walk_end", "end_time", "walk_end_time"),
        "weather_start_temp_c": (
            "weather_start_temp_c", "weather_start_temperature_c",
            "weather_start_temp", "start_temp_c", "start_temperature_c"),
        "weather_start_wind_ms": (
            "weather_start_wind_ms", "weather_start_wind_speed_ms",
            "weather_start_wind_speed", "start_wind_ms",
            "start_wind_speed_ms", "start_wind_speed"),
        "weather_start_rain_mm": (
            "weather_start_rain_mm", "weather_start_rainfall_mm",
            "weather_start_precipitation_mm", "start_rain_mm",
            "start_rainfall_mm", "start_precipitation_mm"),
        "weather_end_temp_c": (
            "weather_end_temp_c", "weather_end_temperature_c",
            "weather_end_temp", "end_temp_c", "end_temperature_c"),
        "weather_end_wind_ms": (
            "weather_end_wind_ms", "weather_end_wind_speed_ms",
            "weather_end_wind_speed", "end_wind_ms",
            "end_wind_speed_ms", "end_wind_speed"),
        "weather_end_rain_mm": (
            "weather_end_rain_mm", "weather_end_rainfall_mm",
            "weather_end_precipitation_mm", "end_rain_mm",
            "end_rainfall_mm", "end_precipitation_mm"),
        "weather_start_temp_desc": (
            "weather_start_temp_desc", "weather_start_temp_note",
            "start_temp_desc"),
        "weather_start_wind_beaufort": (
            "weather_start_wind_beaufort", "weather_start_beaufort",
            "start_wind_beaufort", "start_beaufort"),
        "weather_start_wind_desc": (
            "weather_start_wind_desc", "weather_start_wind_note",
            "start_wind_desc", "start_wind_condition"),
        "weather_start_rain_desc": (
            "weather_start_rain_desc", "weather_start_rain_note",
            "start_rain_desc", "start_rain_condition"),
        "weather_end_temp_desc": (
            "weather_end_temp_desc", "weather_end_temp_note",
            "end_temp_desc"),
        "weather_end_wind_beaufort": (
            "weather_end_wind_beaufort", "weather_end_beaufort",
            "end_wind_beaufort", "end_beaufort"),
        "weather_end_wind_desc": (
            "weather_end_wind_desc", "weather_end_wind_note",
            "end_wind_desc", "end_wind_condition"),
        "weather_end_rain_desc": (
            "weather_end_rain_desc", "weather_end_rain_note",
            "end_rain_desc", "end_rain_condition"),
        "weather_notes": ("weather_notes", "weather_note", "conditions_notes"),
    },
}
GEO_SUFFIX = ".geojson"
GEO_NAME_ALIASES = {
    "site_boundary": "boundary", "siteboundary": "boundary",
    "project_boundary": "boundary", "boundary_file": "boundary",
    "development_boundary": "boundary",
}
WEATHER_ID_ALIASES = ("survey_id", "survey", "survey_ref", "visit_id",
                      "visit", "survey_visit", "event_id")
WEATHER_PHASE_ALIASES = ("phase", "period", "stage", "measurement",
                         "record_type", "timepoint", "when", "survey_phase",
                         "part")
WEATHER_TIME_ALIASES = ("datetime", "timestamp", "observed_at",
                        "observation_datetime", "date_time", "recorded_at",
                        "measured_at", "recorded_on")
WEATHER_NOTE_ALIASES = ("notes", "note", "weather_notes", "conditions_notes")
WEATHER_METRIC_ALIASES = {
    "temp_c": ("temp_c", "temperature_c", "air_temp_c", "air_temperature_c",
               "temp", "temperature"),
    "wind_ms": ("wind_ms", "wind_speed_ms", "wind_speed", "wind",
                "wind_speed_m_s"),
    "rain_mm": ("rain_mm", "rainfall_mm", "precipitation_mm", "precip_mm",
                "rain", "precipitation"),
    # General qualitative conditions ("dry", "light shower", "overcast") are
    # weather evidence, not free-text notes: they belong to a start/end phase.
    "conditions": ("conditions", "condition", "weather_conditions",
                   "weather_condition"),
}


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


def _norm_col(name) -> str:
    return re.sub(r"[\s\-]+", "_", str(name).strip().lower())


def _read_table(path: Path, required: set, kind: str | None = None,
                aliases_by_field=None):
    """Read a CSV and return (records, canonical->source column names)."""
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    norm = {}
    for c in df.columns:
        norm.setdefault(_norm_col(c), c)
    rename = {}
    sources = {}
    if aliases_by_field is None:
        aliases_by_field = COLUMN_ALIASES.get(kind) or {}
    for canon, aliases in aliases_by_field.items():
        for alias in aliases:
            if alias in norm:
                rename[norm[alias]] = canon
                sources[canon] = norm[alias]
                break
    if rename:
        df = df.rename(columns=rename)
    if kind == "observation" and "datetime" not in df.columns \
            and "date" in df.columns:
        df["datetime"] = (df["date"].str.strip() +
                          (" " + df["time"].str.strip()
                           if "time" in df.columns else "")).str.strip()
        sources["datetime"] = "date+time" if "time" in df.columns else "date"
    if missing := required - set(df.columns):
        raise ValueError(f"{path.name} is missing columns: {sorted(missing)} "
                         f"(found: {', '.join(df.columns)})")
    return df.to_dict("records"), sources


def read_table(path: Path, required: set, kind: str | None = None) -> list[dict]:
    """Read a CSV, accepting common header aliases for the canonical fields.

    Headers are matched case-insensitively with spaces/dashes normalised to
    underscores, then renamed to the canonical column names via
    COLUMN_ALIASES[kind]. For observations, a missing `datetime` is
    synthesised from `date` + `time` columns when present.
    """
    return _read_table(path, required, kind)[0]


def _col_tokens(name) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", str(name).lower()) if t]


# Canonical per-phase weather value slots. Numeric measurements keep their
# unit-specific field (temp_c, wind_ms, rain_mm); qualitative records are kept
# verbatim in the *_desc / wind_beaufort fields so checks can distinguish
# "documented qualitatively" from "not recorded" without ever converting a
# Beaufort force or a condition word into an invented number.
WEATHER_FIELDS = ("temp_c", "temp_desc", "wind_ms", "wind_beaufort",
                  "wind_desc", "rain_mm", "rain_desc", "conditions_desc")

_NUM_RE = re.compile(r"^[+-]?\d+(?:\.\d+)?$")
_BEAUFORT_RE = re.compile(
    r"^\s*(?:(b|beaufort|force)\s*)?0*(\d{1,2})\s*(bft|beaufort)?\s*$", re.I)
_WIND_MS_RE = re.compile(
    r"^([+-]?\d+(?:\.\d+)?)\s*(m/s|ms|metres?\s*/\s*s|meters?\s*/\s*s)?$", re.I)


def _weather_metric(col) -> str:
    toks = _col_tokens(col)
    if {"temp", "temperature", "celsius"} & set(toks):
        return "temp_c"
    if "wind" in toks:
        return "wind_ms"
    if {"rain", "rainfall", "precip", "precipitation"} & set(toks):
        return "rain_mm"
    if {"condition", "conditions"} & set(toks) \
            and not {"note", "notes"} & set(toks):
        return "conditions"
    return ""


def _weather_unit(col) -> str:
    """Declared unit of a weather column: 'ms', 'beaufort' or '' (unknown)."""
    toks = set(_col_tokens(col))
    if toks & {"beaufort", "bft", "force"}:
        return "beaufort"
    if toks & {"ms", "mps"} or "m/s" in str(col).lower():
        return "ms"
    return ""


def _is_beaufort(value: str, unit: str) -> bool:
    m = _BEAUFORT_RE.match(value)
    return bool(m) and 0 <= int(m.group(2)) <= 12 and \
        (m.group(1) or m.group(3) or unit == "beaufort")


def _classify_weather(metric: str, unit: str, raw, out: dict) -> None:
    """Sort one raw weather cell into its canonical slot.

    Only values that are genuinely numeric in the declared unit land in the
    numeric fields. Everything else is preserved verbatim as qualitative
    evidence — never coerced, never treated as zero.
    """
    v = str(raw or "").strip()
    if not v:
        return
    if metric == "temp_c":
        try:
            f = float(v)
            if math.isfinite(f):
                out["temp_c"] = v
                return
        except ValueError:
            pass
        out["temp_desc"] = v
    elif metric == "wind_ms":
        if _is_beaufort(v, unit):
            out["wind_beaufort"] = v
            return
        m = _WIND_MS_RE.match(v)
        if m and (m.group(2) or unit == "ms"):
            out["wind_ms"] = m.group(1)
        else:
            out["wind_desc"] = v
    elif metric == "rain_mm":
        if _NUM_RE.match(v):
            out["rain_mm"] = v
        else:
            out["rain_desc"] = v
    elif metric == "conditions":
        # Qualitative only: a conditions column never yields a number, so it
        # is always preserved verbatim as a description.
        out["conditions_desc"] = v


def _weather_phase(col) -> str:
    toks = set(_col_tokens(col))
    start = bool(toks & {"start", "begin", "before"})
    end = bool(toks & {"end", "finish", "after"})
    if start == end:
        return ""
    return "start" if start else "end"


def _phase_value(value) -> str:
    v = str(value or "").strip().lower()
    if any(k in v for k in ("start", "begin", "before")):
        return "start"
    if any(k in v for k in ("end", "finish", "after")):
        return "end"
    return ""


def _pick_col(norm: dict, aliases) -> str:
    for alias in aliases:
        if alias in norm:
            return norm[alias]
    return ""


def _weather_sort_key(rec: dict):
    try:
        dt = datetime.fromisoformat(str(rec.get("datetime") or "").strip())
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=ZoneInfo(config.TIMEZONE))
        return (0, dt.timestamp())
    except (TypeError, ValueError):
        return (1, int(rec.get("source_row") or 0))


def _read_weather_csv(path: Path) -> list[dict]:
    """Read optional weather evidence into canonical start/end records.

    Supports a tidy layout (survey_id + phase + metric columns) and a wide
    layout (start_/end_ metric columns, including weather_start_* names). Rows
    without an explicit phase are inferred later, once survey times are known.
    """
    df = pd.read_csv(path, dtype=str, keep_default_na=False)
    norm = {}
    for c in df.columns:
        norm.setdefault(_norm_col(c), c)
    sid_col = _pick_col(norm, WEATHER_ID_ALIASES)
    if not sid_col:
        raise ValueError(f"{path.name} is missing a survey id column "
                         f"(found: {', '.join(df.columns)})")
    time_col = _pick_col(norm, WEATHER_TIME_ALIASES)
    notes_col = _pick_col(norm, WEATHER_NOTE_ALIASES)
    rows = df.to_dict("records")
    out = []

    def base_rec(row: dict, n: int) -> dict:
        return {"survey_id": (row.get(sid_col) or "").strip(), "phase": "",
                "datetime": (row.get(time_col) or "").strip() if time_col else "",
                "notes": (row.get(notes_col) or "").strip() if notes_col else "",
                "source_row": n, **{k: "" for k in WEATHER_FIELDS}}

    wide = {}
    for ncol, orig in norm.items():
        phase, metric = _weather_phase(ncol), _weather_metric(ncol)
        if phase and metric:
            wide[(phase, metric)] = (orig, _weather_unit(ncol))
    if wide:
        for n, row in enumerate(rows, start=2):
            by_phase = {}
            for (phase, metric), (col, unit) in wide.items():
                _classify_weather(metric, unit, row.get(col),
                                  by_phase.setdefault(phase, {}))
            for phase, metrics in by_phase.items():
                out.append({**base_rec(row, n), "phase": phase, **metrics})
        return out

    phase_col = _pick_col(norm, WEATHER_PHASE_ALIASES)
    metric_cols = []
    seen_cols = set()
    for metric, aliases in WEATHER_METRIC_ALIASES.items():
        col = _pick_col(norm, aliases)
        if col and col not in seen_cols:
            metric_cols.append((metric, col, _weather_unit(col)))
            seen_cols.add(col)
    # Additional unphased metric columns the alias list does not name
    # (e.g. a Beaufort column sitting beside a numeric wind column).
    for ncol, orig in norm.items():
        metric = _weather_metric(ncol)
        if metric and not _weather_phase(ncol) and orig not in seen_cols:
            metric_cols.append((metric, orig, _weather_unit(ncol)))
            seen_cols.add(orig)
    for n, row in enumerate(rows, start=2):
        rec = base_rec(row, n)
        if phase_col:
            rec["phase"] = _phase_value(row.get(phase_col))
        for metric, col, unit in metric_cols:
            _classify_weather(metric, unit, row.get(col), rec)
        if any(rec[k] for k in ("survey_id", "phase", "datetime", "notes")
               + WEATHER_FIELDS):
            out.append(rec)
    return out


def _survey_lookup(run: str):
    surveys = store.all_(run, "survey")
    by_key = {}
    for sid, s in surveys.items():
        by_key[s["id"]] = sid
        src = (s.get("source_id") or "").strip()
        if src:
            by_key.setdefault(src, sid)
    return surveys, by_key


def _merge_weather(run: str, warnings: list) -> None:
    """Join weather records onto survey visits and fill missing fields."""
    weather = store.all_(run, "weather")
    if not weather:
        return
    surveys, by_key = _survey_lookup(run)
    resolved, unphased = {}, {}
    for wid, w in weather.items():
        key = (w.get("survey_id") or "").strip()
        sid = by_key.get(key) or by_key.get(key.replace(" ", ""))
        if sid is None:
            warnings.append(f"{w.get('source_file', 'weather.csv')} row "
                            f"{w.get('source_row', '?')}: weather record {wid} "
                            f"has unknown survey_id {key!r}")
            continue
        resolved[wid] = sid
        if w.get("phase") not in ("start", "end"):
            unphased.setdefault(sid, []).append(wid)

    # Infer missing start/end phases for tidy rows that only carry a timestamp
    # or row order. Explicit phases win; a single unphased record fills 'start'
    # so the missing 'end' record is still reported as incomplete.
    for sid, wids in unphased.items():
        explicit = {weather[w].get("phase") for w in weather
                    if resolved.get(w) == sid and weather[w].get("phase") in ("start", "end")}
        missing = [p for p in ("start", "end") if p not in explicit]
        for wid in sorted(wids, key=lambda i: _weather_sort_key(weather[i])):
            if not missing:
                break
            weather[wid]["phase"] = missing.pop(0)
            weather[wid]["phase_inferred"] = True
            store.put(run, "weather", wid, weather[wid])

    for wid, w in weather.items():
        sid = resolved.get(wid)
        phase = w.get("phase")
        if sid is None:
            continue
        if phase not in ("start", "end"):
            if any((w.get(m) or "").strip() for m in WEATHER_FIELDS):
                warnings.append(f"{w.get('source_file', 'weather.csv')} row "
                                f"{w.get('source_row', '?')}: weather record {wid} "
                                "has no start/end phase and was not merged")
            continue
        survey = surveys[sid]
        for metric in WEATHER_FIELDS:
            value = (w.get(metric) or "").strip()
            if not value:
                continue
            field = f"weather_{phase}_{metric}"
            if not (survey.get(field) or "").strip():
                survey[field] = value
            elif survey[field] != value:
                warnings.append(f"{w.get('source_file', 'weather.csv')} row "
                                f"{w.get('source_row', '?')}: {field} for {sid} "
                                f"conflicts with surveys.csv ({survey[field]!r} vs {value!r})")
        if (w.get("notes") or "").strip() and not (survey.get("weather_notes") or "").strip():
            survey["weather_notes"] = w["notes"].strip()
        ids = survey.setdefault("weather_evidence_ids", [])
        if wid not in ids:
            ids.append(wid)
        store.put(run, "survey", sid, survey)


def _geo_logical_name(stem: str) -> str:
    key = re.sub(r"[^a-z0-9]+", "_", str(stem).lower()).strip("_")
    return GEO_NAME_ALIASES.get(key, key)


def _pick_report(d: Path, meta: dict) -> Path:
    if meta.get("report_file"):
        p = (d / meta["report_file"]).resolve()
        if d not in p.parents or p.suffix.lower() not in REPORT_SUFFIXES or not p.is_file():
            raise ValueError(f"project.json report_file {meta['report_file']!r} is not a "
                             f"usable report inside the project")
        return p
    candidates = [p for p in d.iterdir()
                  if p.is_file() and p.suffix.lower() in REPORT_SUFFIXES]
    if not candidates:
        raise ValueError("No report file found. Expected a .pdf, .docx, .md "
                         "or .txt report in the project folder (or set "
                         "\"report_file\" in project.json).")
    # Files named report.* win; a single one is used directly and several
    # are ambiguous. With no report.* name, any report-format file is
    # accepted, preferring pdf > docx > md > txt to break ties.
    named = [p for p in candidates if p.name.lower().startswith("report")]
    if len(named) > 1:
        raise ValueError("Ambiguous report files: "
                         + ", ".join(p.name for p in sorted(named))
                         + ". Set \"report_file\" in project.json to choose one.")
    if named:
        return named[0]
    best_rank = min(REPORT_SUFFIX_RANK[p.suffix.lower()] for p in candidates)
    best = [p for p in candidates
            if REPORT_SUFFIX_RANK[p.suffix.lower()] == best_rank]
    if len(best) > 1:
        raise ValueError("Ambiguous report files: "
                         + ", ".join(p.name for p in sorted(best))
                         + ". Set \"report_file\" in project.json to choose one.")
    return best[0]


def _finite_float(value) -> float | None:
    try:
        x = float(str(value or "").strip())
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _coordinate_ingestion(file: str, row_no: int, row: dict,
                          sources: dict) -> dict:
    """Transparent per-observation coordinate parse record for the audit trail."""
    lat_raw = (row.get("lat") or "").strip()
    lon_raw = (row.get("lon") or "").strip()
    unc_raw = (row.get("uncertainty_m") or "").strip()
    lat, lon, unc = (_finite_float(lat_raw), _finite_float(lon_raw),
                     _finite_float(unc_raw))
    valid = lat is not None and lon is not None \
        and -90 <= lat <= 90 and -180 <= lon <= 180
    return {
        "source_file": file, "source_row": row_no,
        "source_columns": {k: sources[k] for k in
                           ("lat", "lon", "uncertainty_m") if sources.get(k)},
        "latitude_raw": lat_raw or None, "longitude_raw": lon_raw or None,
        "uncertainty_m_raw": unc_raw or None,
        "latitude": lat, "longitude": lon, "uncertainty_m": unc,
        "coordinate_status": "valid" if valid else "invalid_or_missing",
        "uncertainty_status": "recorded" if unc is not None else "missing",
    }


SNAPSHOT_MANIFEST_NAME = "FIELDPROOF_EVIDENCE_MANIFEST.json"


def _snapshot_evidence(run: str, d: Path, files: dict,
                       manifest_sha: str) -> dict:
    """Freeze the ingested project files into an immutable per-run archive.

    Only paths present in the ingestion manifest are copied. Each copy is
    re-hashed and must match the manifest digest; any mismatch, unsafe path
    or escaping symlink aborts ingestion and discards the partial snapshot.
    The completed snapshot is moved into place atomically.
    """
    if not run or Path(run).name != run:
        raise ValueError(f"unsafe run id for evidence snapshot: {run!r}")
    base = config.OUTPUT / "evidence_snapshots"
    base.mkdir(parents=True, exist_ok=True)
    final = base / run
    tmp = Path(tempfile.mkdtemp(prefix=f".snap-{run}-", dir=base))
    try:
        entries = []
        for rel in sorted(files):
            pure = PurePosixPath(rel)
            if pure.is_absolute() or any(
                    part in ("", ".", "..") for part in pure.parts):
                raise ValueError(f"unsafe manifest path {rel!r}")
            src = d / rel
            resolved = src.resolve()
            if d not in resolved.parents or src.is_symlink() \
                    or not resolved.is_file():
                raise ValueError(
                    f"manifest path escapes the project folder: {rel!r}")
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dest)
            digest = _sha256(dest)
            if digest != files[rel]["sha256"]:
                raise ValueError(
                    f"snapshot hash mismatch for {rel}: evidence changed "
                    "during ingestion")
            entries.append({"path": rel, "sha256": digest,
                            "bytes": dest.stat().st_size})
        body = {
            "run_id": run,
            "manifest_sha256": manifest_sha,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "files": entries,
        }
        (tmp / SNAPSHOT_MANIFEST_NAME).write_text(
            json.dumps(body, indent=2))
        if final.exists():
            shutil.rmtree(final)
        os.rename(tmp, final)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        raise
    return {"relative_dir": f"evidence_snapshots/{run}",
            "manifest_sha256": manifest_sha,
            "recorded_at": body["recorded_at"]}


def _store_rows(run: str, kind: str, file: str, sha: str, rows: list[dict],
                column_sources: dict | None = None,
                avoid_collisions: bool = False) -> list[str]:
    """Store each CSV row under its own namespace; preserve and flag duplicate IDs.

    `source_id` always holds the ORIGINAL identifier from the file (empty when
    the record had none); `generated_id` records that the internal id was
    synthesised so integrity checks can flag the missing original ID.
    """
    used, warnings = set(), []
    column_sources = column_sources or {}
    for n, row in enumerate(rows, start=2):  # row 1 is the header
        source_id = (row.get("id") or "").strip()
        internal = source_id or f"{kind}-{n}"
        duplicate = internal in used
        # Non-NBW packs have several record kinds that may reuse an ID (pond
        # "1", sample "1"). Prefix so every citation resolves to one record.
        if avoid_collisions and store.lookup(run, internal) is not None \
                and not duplicate:
            internal = f"{kind}:{internal}"
        if duplicate:
            internal = f"{internal}~{n}"
            warnings.append(f"{file} row {n}: duplicate id {source_id!r} kept as {internal}")
        used.add(internal)
        body = {
            **row, "id": internal, "source_id": source_id,
            "generated_id": not bool(source_id), "duplicate_id": duplicate,
            "kind": kind, "source_file": file, "source_row": n,
            "file_sha256": sha}
        if kind == "observation":
            body["coordinate_ingestion"] = _coordinate_ingestion(
                file, n, row, column_sources)
        store.put(run, kind, internal, body)
    return warnings


def _validate_project(meta: dict):
    """Reject unsupported projects before processing; return the module."""
    from .surveys.registry import module_for_meta
    module = module_for_meta(meta)
    for key, want in (("jurisdiction", module.jurisdiction),
                      ("timezone", module.timezone)):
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
    return module


def ingest(run: str, name: str) -> dict:
    d = project_dir(name)
    if not (d / "project.json").is_file():
        raise ValueError(f"{d.name}: missing required file project.json")
    meta = json.loads((d / "project.json").read_text())
    module = _validate_project(meta)
    # Freeze the method and rulebook identity into this run.
    meta["survey_module_id"] = module.id
    meta["survey_type"] = module.survey_type
    for required in (t.filename for t in module.tables if not t.optional):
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
    manifest_sha = hashlib.sha256(json.dumps(
        files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    # Freeze the original evidence files before any parsing — later project
    # edits must never change what this run audited.
    snapshot = _snapshot_evidence(run, d, files, manifest_sha)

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
    for spec in module.tables:
        kind, file = spec.kind, spec.filename
        if file not in files:
            if not spec.optional:
                raise ValueError(f"{d.name}: {file} was skipped or unreadable")
            continue
        sha = files[file]["sha256"]
        rows, column_sources = _read_table(d / file, set(spec.required), kind,
                                           spec.aliases)
        warnings += _store_rows(run, kind, file, sha, rows,
                                column_sources=column_sources,
                                avoid_collisions=module.experimental)

    # Optional weather evidence (weather.csv, survey_weather.csv, ...). Rows
    # are stored as citable WX records, then joined onto the survey visits.
    weather_count = 0
    table_files = {t.filename for t in module.tables}
    for p in sorted(d.rglob("*.csv")):
        rel = p.relative_to(d).as_posix()
        if rel in table_files or \
                "weather" not in _col_tokens(p.stem):
            continue
        if rel.split("/", 1)[0] == "photos" or rel not in files:
            continue
        sha = files[rel]["sha256"]
        try:
            parsed = _read_weather_csv(p)
        except Exception as e:
            warnings.append(f"{rel}: unreadable weather CSV ({e})")
            continue
        for rec in parsed:
            weather_count += 1
            wid = f"WX-{weather_count}"
            store.put(run, "weather", wid, {
                **rec, "id": wid, "kind": "weather", "source_id": "",
                "generated_id": True, "source_file": rel,
                "file_sha256": sha})
    _merge_weather(run, warnings)

    # GeoJSON: traceable evidence records plus the parsed features checks need.
    # Recognised logical names are canonical (site_boundary -> boundary) so an
    # evidence pack does not have to use the app's exact filename spelling.
    geo = {}
    for f in sorted(d.rglob(f"*{GEO_SUFFIX}")):
        rel = f.relative_to(d).as_posix()
        if rel not in files:
            continue
        try:
            data = json.loads(f.read_text())
        except ValueError as e:
            warnings.append(f"{rel}: unreadable GeoJSON ({e})")
            continue
        logical = _geo_logical_name(f.stem)
        if logical in geo:
            warnings.append(f"{rel}: ignored because {logical}.geojson was "
                            "already supplied by another file")
            continue
        geo[logical] = data
        feats = data.get("features") if isinstance(data, dict) else None
        store.put(run, "evidence", f"GEO-{logical}", {
            "kind": "geojson", "file": rel, "file_sha256": files[rel]["sha256"],
            "source_name": f.name, "canonical_name": logical,
            "feature_count": len(feats) if isinstance(feats, list) else 0,
            "locator": rel})

    photos_dir = d / "photos"
    meta["photos"] = sorted(p.relative_to(d).as_posix()
                            for p in photos_dir.rglob("*")
                            if p.is_file() and not p.is_symlink()) if photos_dir.is_dir() else []

    meta["files"] = files
    meta["evidence_manifest_sha256"] = manifest_sha
    meta["ingest_warnings"] = warnings
    store.put(run, "meta", "project", {**meta, "folder": name.strip()})
    store.put(run, "meta", "geo", geo)
    store.put(run, "meta", "evidence_manifest",
              {"algorithm": "sha256", "files": files,
               "manifest_sha256": manifest_sha,
               "recorded_at": datetime.now(timezone.utc).isoformat()})
    store.put(run, "meta", "evidence_snapshot", snapshot)
    store.put(run, "meta", "ingestion",
              {"files": len(files), "pages": len(pages), "warnings": warnings,
               "report_readable": meta["report_readable"],
               "evidence_manifest_sha256": manifest_sha})

    # External biodiversity reference context: a read-only snapshot of which
    # imported datasets/records were relevant to this run. Never fatal —
    # audits must work with the reference DB absent.
    try:
        from .biodiversity import service as _biodiversity
        _biodiversity.attach_run_context(run)
    except Exception:
        pass
    return meta


def records(run: str, kind: str) -> list[dict]:
    return list(store.all_(run, kind).values())
