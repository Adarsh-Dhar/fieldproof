"""Pre-audit evidence readiness inspection.

Read-only: never creates audit runs, writes store records, calls a model or
modifies project files. It reuses the ingest.py parsers and validators so the
readiness verdict agrees with what the audit will actually accept.

Severity model — three check outcomes, one overall status:

- ``passed``   — structurally usable.
- ``warning``  — usable but degraded; the audit may legitimately need to
  report the underlying defect (e.g. an observation referencing an unknown
  survey). Warnings never block an audit.
- ``blocker``  — the evidence cannot be processed well enough to run an
  audit at all (missing/ambiguous/unreadable required input).

Overall status: ``blocked`` if any blocker, else ``ready_with_warnings`` if
any warning, else ``ready``. Readiness describes input quality only — it is
not an ecological compliance score.
"""
import hashlib
import json
import math
import mimetypes
import re
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from shapely.geometry import shape

from . import config, store
from .checks import SUPPORTED_GEOM_TYPES
from .ingest import (GEO_SUFFIX, OBS_REQUIRED, REPORT_SUFFIXES,
                     SURVEY_REQUIRED, _col_tokens, _finite_float,
                     _geo_logical_name, _norm_col, _pick_report,
                     _read_table, _read_weather_csv, _sha256,
                     _validate_project, _weather_phase, _weather_sort_key,
                     project_dir, read_pages)
from .surveys.registry import module_for_meta

SEASONS = {"spring", "summer", "autumn", "winter"}
IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".heic", ".heif", ".tif", ".tiff"}
# GeoJSON layers the audit knows how to use, mapped to a human label.
GEO_LAYERS = {"boundary": "site boundary", "planned_route": "planned route",
              "survey_tracks": "recorded tracks", "habitats": "habitat polygons"}
# Columns whose non-empty values count as weather documentation, even when
# they use project-specific names the canonical aliases do not cover
# (e.g. p-1's temperature_c / wind_beaufort / weather_start columns).
_WEATHER_COL = re.compile(r"weather|temp|wind|rain|beaufort|condition")

STATUS_RANK = {"passed": 0, "warning": 1, "blocker": 2}

# Per-field value checks for columns with a defined type. Only non-empty
# values are validated — a blank optional cell is not a type error, and
# qualitative weather descriptions ("overcast", "light rain") live in the
# *_desc columns which are deliberately absent here.
_TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})(?::(\d{2}))?$")
_FIELD_RULES = {
    "observation": {
        "datetime": ("datetime", "Invalid observation timestamp",
                     "Use an ISO 8601 timestamp with a valid date and time."),
        "lat": ("number", "Invalid latitude",
                "Use a decimal latitude between -90 and 90."),
        "lon": ("number", "Invalid longitude",
                "Use a decimal longitude between -180 and 180."),
        "uncertainty_m": ("number", "Invalid location uncertainty",
                          "Use a non-negative distance in metres."),
    },
    "survey": {
        "walk_start": ("time", "Invalid walk start time",
                       "Use a 24-hour HH:MM or HH:MM:SS time."),
        "walk_end": ("time", "Invalid walk end time",
                     "Use a 24-hour HH:MM or HH:MM:SS time."),
        "weather_start_temp_c": ("number", "Invalid start temperature",
                                 "Use a numeric temperature in degrees Celsius."),
        "weather_start_wind_ms": ("number", "Invalid start wind speed",
                                  "Use a numeric wind speed in m/s."),
        "weather_start_rain_mm": ("number", "Invalid start rainfall",
                                  "Use a numeric rainfall total in mm."),
        "weather_end_temp_c": ("number", "Invalid end temperature",
                               "Use a numeric temperature in degrees Celsius."),
        "weather_end_wind_ms": ("number", "Invalid end wind speed",
                                "Use a numeric wind speed in m/s."),
        "weather_end_rain_mm": ("number", "Invalid end rainfall",
                                "Use a numeric rainfall total in mm."),
    },
}


def _valid_datetime(v) -> bool:
    try:
        datetime.fromisoformat(str(v).strip().replace("Z", "+00:00"))
        return True
    except (TypeError, ValueError):
        return False


def _valid_date(v) -> bool:
    try:
        date.fromisoformat(str(v).strip()[:10])
        return True
    except (TypeError, ValueError):
        return False


def _valid_time(v) -> bool:
    m = _TIME_RE.match(str(v).strip())
    if not m:
        return False
    h, mi, s = int(m.group(1)), int(m.group(2)), int(m.group(3) or 0)
    return h < 24 and mi < 60 and s < 60


def _valid_number(v) -> bool:
    try:
        return math.isfinite(float(str(v).strip()))
    except (TypeError, ValueError):
        return False


_FIELD_VALIDATORS = {"datetime": _valid_datetime, "date": _valid_date,
                     "time": _valid_time, "number": _valid_number}


def _check(cid, category, title, status, message,
           file=None, locator=None, action=None) -> dict:
    return {"id": cid, "category": category, "title": title,
            "status": status, "message": message, "file": file,
            "locator": locator, "action": action}


def _worst(checks: list[dict]) -> str:
    return max((c["status"] for c in checks), key=lambda s: STATUS_RANK[s],
               default="passed")


def _merge_check(checks: list[dict], cid: str, category: str, title: str,
                 problems: list[str], passed_msg: str,
                 file=None, locator=None, action=None) -> None:
    """Emit one check per logical area: warning/blocker with all problems,
    or a single passed entry when there is nothing to report."""
    if problems:
        checks.append(_check(cid, category, title, "warning",
                             " ".join(problems[:6])
                             + (f" (+{len(problems) - 6} more)"
                                if len(problems) > 6 else ""),
                             file=file, locator=locator, action=action))
    else:
        checks.append(_check(cid, category, title, "passed", passed_msg,
                             file=file))


def _inventory(d: Path):
    """Mirror ingest.ingest's file manifest exactly: same skip rules, same
    canonical hashing, so manifest_sha256 matches a real audit's."""
    files, skipped = {}, []
    for p in sorted(d.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(d).as_posix()
        if p.is_symlink():
            skipped.append(("symlink", rel))
            continue
        if p.stat().st_size > config.MAX_FILE_BYTES:
            skipped.append(("oversized", rel))
            continue
        files[rel] = {"sha256": _sha256(p), "bytes": p.stat().st_size,
                      "type": p.suffix.lower()
                      or mimetypes.guess_type(rel)[0] or "file"}
    manifest_sha = hashlib.sha256(json.dumps(
        files, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return files, skipped, manifest_sha


def _check_project_json(d: Path, checks: list[dict]):
    meta = None
    pj = d / "project.json"
    if not pj.is_file():
        checks.append(_check(
            "project_metadata", "Project configuration", "Project metadata",
            "blocker", "project.json is missing. Every project needs a "
            "project.json describing the site before evidence can be audited.",
            file="project.json",
            action="Create the project (or restore project.json) with name, "
                   "lat, lon, jurisdiction, survey_type and timezone."))
        return None
    try:
        meta = json.loads(pj.read_text())
        if not isinstance(meta, dict):
            raise ValueError("project.json must contain a JSON object")
    except Exception as e:
        checks.append(_check(
            "project_metadata", "Project configuration", "Project metadata",
            "blocker", f"project.json is not valid JSON: {e}",
            file="project.json",
            action="Fix project.json so it parses as a JSON object."))
        return None
    checks.append(_check("project_metadata", "Project configuration",
                         "Project metadata", "passed",
                         "project.json is present and valid JSON.",
                         file="project.json"))

    try:
        module = _validate_project(meta)
        checks.append(_check(
            "project_scope", "Project configuration",
            "Coordinates, jurisdiction and survey type", "passed",
            "Jurisdiction, survey type, timezone and coordinates are "
            "within the supported audit scope "
            f"({'England NBW' if not module.experimental else module.display_name}).",
            file="project.json"))
    except ValueError as e:
        checks.append(_check(
            "project_scope", "Project configuration",
            "Coordinates, jurisdiction and survey type", "blocker", str(e),
            file="project.json",
            action="Correct project.json: choose a registered survey module "
                   "(default: England NBW), jurisdiction England and the "
                   "Europe/London timezone."))

    problems = []
    if meta.get("as_of"):
        try:
            date.fromisoformat(str(meta["as_of"])[:10])
        except ValueError:
            problems.append(f"as_of {meta['as_of']!r} is not an ISO date")
    bad_seasons = [s for s in (meta.get("required_seasons") or [])
                   if s not in SEASONS]
    if bad_seasons:
        problems.append(f"unknown required_seasons {bad_seasons}")
    if not str(meta.get("timezone") or "").strip():
        problems.append("timezone is empty")
    else:
        try:
            ZoneInfo(str(meta["timezone"]))
        except (ZoneInfoNotFoundError, ValueError):
            problems.append(f"timezone {meta['timezone']!r} is not recognised")
    _merge_check(checks, "project_details", "Project configuration",
                 "Optional project fields", problems,
                 "Optional metadata fields (as_of, seasons, timezone) are valid.",
                 file="project.json",
                 action="Correct the flagged fields in project.json.")
    return meta


def _check_report(d: Path, meta: dict | None, files: dict,
                  checks: list[dict]) -> None:
    cid, cat, title = "survey_report", "Required evidence", "Survey report"
    try:
        report = _pick_report(d, meta if isinstance(meta, dict) else {})
    except ValueError as e:
        checks.append(_check(cid, cat, title, "blocker", str(e),
                             action="Upload one readable .pdf, .docx, .md or "
                                    ".txt report, or set \"report_file\" in "
                                    "project.json to choose it."))
        return
    rel = report.relative_to(d).as_posix()
    if rel not in files:
        checks.append(_check(
            cid, cat, title, "blocker",
            f"{report.name} exceeds the {config.MAX_FILE_BYTES // (1024 * 1024)} MB "
            "ingestion limit and would be skipped.", file=rel,
            action="Reduce the file size or split the report."))
        return
    try:
        pages = read_pages(report)
    except Exception as e:
        checks.append(_check(
            cid, cat, title, "blocker",
            f"{report.name} could not be read: {e}", file=rel,
            action="Re-upload a readable report file."))
        return
    textless = (not pages) or all(p.get("unreadable") for p in pages)
    if textless:
        checks.append(_check(
            cid, cat, title, "blocker",
            f"{report.name} contains no extractable text (it may be a "
            "scanned image or empty).", file=rel,
            action="Upload a text-based report or a searchable PDF."))
        return
    checks.append(_check(
        cid, cat, title, "passed",
        f"Readable {report.suffix.lstrip('.').upper()} report found "
        f"({len(pages)} sections).", file=rel))


def _check_csv(d: Path, files: dict, fname: str, required: set,
               kind: str, cid: str, title: str, checks: list[dict]):
    """Parse one required CSV through the real ingest parser.

    Returns (rows, column_sources) on success, None after recording a
    blocker. Missing columns and unreadable files are blockers; anything
    the parser accepts is structurally fine for the audit.
    """
    cat = "Required evidence"
    on_disk = (d / fname).is_file()
    if fname not in files:
        if on_disk:
            checks.append(_check(
                cid, cat, title, "blocker",
                f"{fname} exceeds the "
                f"{config.MAX_FILE_BYTES // (1024 * 1024)} MB ingestion limit "
                "and would be skipped.", file=fname,
                action="Reduce the file size and upload it again."))
        else:
            noun = "observation register" if kind == "observation" \
                else "survey register"
            checks.append(_check(
                cid, cat, title, "blocker",
                f"{fname} is missing. Upload the {noun} before starting "
                "the audit.", file=fname,
                action=f"Upload {fname} with the required columns."))
        return None
    try:
        rows, sources = _read_table(d / fname, required, kind)
    except ValueError as e:
        checks.append(_check(cid, cat, title, "blocker", str(e), file=fname,
                             action=f"Fix the header row of {fname} and "
                                    "re-upload it."))
        return None
    except Exception as e:
        checks.append(_check(cid, cat, title, "blocker",
                             f"{fname} could not be parsed: {e}", file=fname,
                             action=f"Re-upload a valid CSV as {fname}."))
        return None
    usable = [r for r in rows
              if any(str(v or "").strip() for v in r.values())]
    if not usable:
        checks.append(_check(cid, cat, title, "blocker",
                             f"{fname} contains no usable records.",
                             file=fname,
                             action=f"Add at least one data row to {fname}."))
        return None
    checks.append(_check(cid, cat, title, "passed",
                         f"{len(usable)} records parsed from {fname}.",
                         file=fname))
    return rows, sources


def _row_id(row: dict) -> str:
    return str(row.get("id") or "").strip()


def _check_record_integrity(survey_rows, obs_rows, checks):
    cat = "Data consistency"
    problems = []
    for fname, rows in (("surveys.csv", survey_rows),
                        ("observations.csv", obs_rows)):
        if rows is None:
            continue
        seen, dups, missing = {}, 0, 0
        for n, r in enumerate(rows, start=2):
            rid = _row_id(r)
            if not rid:
                missing += 1
                continue
            if rid in seen:
                dups += 1
            seen[rid] = n
        if missing:
            problems.append(f"{fname}: {missing} record(s) have no id")
        if dups:
            problems.append(f"{fname}: {dups} duplicate record id(s)")
    _merge_check(checks, "record_ids", cat, "Record identifiers", problems,
                 "All survey and observation records have unique ids.",
                 file="surveys.csv / observations.csv",
                 action="Give every record a unique id and re-upload the CSV.")


def _check_surveys_meta(survey_rows, checks):
    """Warn (never block) on survey rows whose date cannot be parsed."""
    if not survey_rows:
        return
    bad = []
    for n, r in enumerate(survey_rows, start=2):
        v = str(r.get("survey_date") or "").strip()
        try:
            date.fromisoformat(v[:10])
        except ValueError:
            bad.append(f"row {n} ({v!r})")
    _merge_check(checks, "survey_dates", "Data consistency",
                 "Survey dates", bad and
                 [f"surveys.csv: {len(bad)} survey date(s) are not ISO dates: "
                  + ", ".join(bad[:5])],
                 "All survey dates are valid ISO dates.",
                 file="surveys.csv",
                 action="Correct the survey_date values in surveys.csv.")


def _check_references(survey_rows, obs_rows, checks):
    if obs_rows is None or survey_rows is None:
        # Without a parsed survey register every reference is unverifiable;
        # the surveys_csv blocker already explains the situation.
        return
    survey_ids = {_row_id(r) for r in (survey_rows or []) if _row_id(r)}
    problems = []
    for n, r in enumerate(obs_rows, start=2):
        ref = str(r.get("survey_id") or "").strip()
        if not ref:
            problems.append(f"row {n}: observation has no survey_id")
        elif ref not in survey_ids:
            problems.append(f"row {n}: references unknown survey {ref!r}")
    _merge_check(checks, "survey_references", "Data consistency",
                 "Survey references", problems,
                 "Every observation references a known survey.",
                 file="observations.csv", locator="per-row",
                 action="Correct the survey_id values or add the missing "
                        "survey records.")


def _check_coordinates(obs_rows, checks):
    if obs_rows is None:
        return
    problems = []
    for n, r in enumerate(obs_rows, start=2):
        lat, lon = _finite_float(r.get("lat")), _finite_float(r.get("lon"))
        coords_ok = lat is not None and lon is not None \
            and -90 <= lat <= 90 and -180 <= lon <= 180
        unc = _finite_float(r.get("uncertainty_m"))
        if not coords_ok:
            problems.append(
                f"row {n}: missing or out-of-range latitude/longitude")
        if unc is None:
            problems.append(f"row {n}: uncertainty_m is missing")
    _merge_check(checks, "coordinate_completeness", "Data diagnostics",
                 "Coordinate completeness", problems,
                 "All observations have valid coordinates and recorded "
                 "uncertainty.",
                 file="observations.csv", locator="per-row",
                 action="Fill in latitude, longitude and uncertainty_m for "
                        "the flagged rows.")


def _check_field_types(survey_rows, obs_rows, checks, diagnostics):
    """Warn on values that cannot be parsed as their declared type.

    Every problem is also appended to ``diagnostics`` in the row/field
    shape the UI needs for per-cell correction guidance. These are
    warnings only — a mistyped value does not make the file unprocessable.
    """
    problems = []
    tables = (("surveys.csv", survey_rows, "survey"),
              ("observations.csv", obs_rows, "observation"))
    for fname, rows, kind in tables:
        if not rows:
            continue
        rules = dict(_FIELD_RULES.get(kind, {}))
        if kind == "survey":
            # survey_date has its own aggregate check; still emit the
            # row-level diagnostic so the UI can point at the cell.
            rules.setdefault("survey_date", (
                "date", "Invalid survey date",
                "Use an ISO 8601 date (YYYY-MM-DD)."))
        for n, r in enumerate(rows, start=2):
            for field, (vtype, msg, fix) in rules.items():
                raw = r.get(field)
                if raw is None or not str(raw).strip():
                    continue
                if not _FIELD_VALIDATORS[vtype](raw):
                    problems.append(f"{fname} row {n} field {field!r}: {msg}")
                    diagnostics.append({
                        "file": fname, "row": n, "field": field,
                        "status": "warning", "message": msg,
                        "correction": fix})
    _merge_check(checks, "field_types", "Data diagnostics",
                 "Field data types", problems,
                 "All typed fields contain parseable values.",
                 file="surveys.csv / observations.csv", locator="per-row",
                 action="Correct the flagged values and re-upload the "
                        "CSV files.")


def _latest_approved_run(project: str):
    """Newest finished run of this project whose reviewer approved it."""
    try:
        for run in reversed(store.runs_for_project(project)):
            approval = store.get(run, "meta", "approval") or {}
            if approval.get("decision") == "approve":
                return run
    except Exception:
        pass
    return None


def _check_file_history(project: str, files: dict, checks: list[dict],
                        diagnostics: list[dict]) -> None:
    """Evidence version history and drift since the last approved audit.

    Upload events recorded under ``fileops:{project}`` let us show which
    files have had multiple recorded versions, and comparing the current
    manifest against the most recent approved run's manifest surfaces
    added/modified/removed evidence — a warning, never a verdict.
    """
    problems = []
    try:
        events = [e for e in store.all_(f"fileops:{project}", "file_audit")
                  .values()
                  if e.get("action") == "upload" and e.get("path")]
    except Exception:
        events = []
    versions: dict[str, list] = {}
    for e in events:
        versions.setdefault(str(e["path"]), []).append(e)
    for path, evs in sorted(versions.items()):
        hashes = sorted({e.get("sha256") for e in evs if e.get("sha256")})
        cur = (files.get(path) or {}).get("sha256")
        prev = [h for h in hashes if h != cur]
        if len(hashes) < 2 and (not prev or cur in hashes):
            continue
        shown = ", ".join(h[:12] + "…" for h in prev[:3]) or "none recorded"
        problems.append(
            f"{path}: {len(hashes)} recorded version(s) — current "
            f"{str(cur)[:12] + '…' if cur else 'unhashed'}, previous {shown}")
        diagnostics.append({
            "file": path, "row": None, "field": "sha256",
            "status": "warning",
            "message": f"{path} has {len(hashes)} recorded upload "
                       "version(s); the current file differs from at "
                       "least one earlier upload.",
            "correction": "Confirm the latest upload is the intended "
                          "evidence before starting the audit."})

    approved = _latest_approved_run(project)
    if approved:
        try:
            prev_man = store.get(approved, "meta", "evidence_manifest") or {}
            prev_files = prev_man.get("files") or {}
        except Exception:
            prev_files = {}
        cur_paths, prev_paths = set(files), set(prev_files)
        added = sorted(cur_paths - prev_paths)
        removed = sorted(prev_paths - cur_paths)
        modified = sorted(
            p for p in cur_paths & prev_paths
            if files[p].get("sha256") != (prev_files.get(p) or {})
            .get("sha256"))
        if added or removed or modified:
            detail = []
            if added:
                detail.append(f"added: {', '.join(added[:4])}")
            if modified:
                detail.append(f"modified: {', '.join(modified[:4])}")
            if removed:
                detail.append(f"removed: {', '.join(removed[:4])}")
            problems.append(
                f"Evidence differs from approved audit {approved} — "
                + "; ".join(detail))
            diagnostics.append({
                "file": None, "row": None, "field": "manifest",
                "status": "warning",
                "message": "The evidence set changed since the last "
                           "approved audit of this project.",
                "correction": "Review the added/modified/removed files "
                              "and re-check readiness before auditing."})
    _merge_check(checks, "file_history", "File inventory",
                 "Evidence versions and changes", problems,
                 "No conflicting file versions and no drift since the "
                 "last approved audit.",
                 action="Review the flagged files before starting an "
                        "audit.")


def _spatial_preview(d: Path, files: dict, obs_rows) -> dict:
    """Pre-audit coordinate check: plottable points, boundary, and the
    observations that cannot be placed on a map."""
    points, unplottable = [], []
    for n, r in enumerate(obs_rows or [], start=2):
        rid = _row_id(r) or f"row {n}"
        lat_raw, lon_raw = r.get("lat"), r.get("lon")
        lat, lon = _finite_float(lat_raw), _finite_float(lon_raw)
        if lat is not None and lon is not None \
                and -90 <= lat <= 90 and -180 <= lon <= 180:
            points.append({
                "id": rid, "row": n, "lat": lat, "lon": lon,
                "species": str(r.get("species") or ""),
                "datetime": str(r.get("datetime") or "")})
        else:
            unplottable.append({
                "row": n, "id": rid,
                "lat": str(lat_raw or ""), "lon": str(lon_raw or ""),
                "message": "Missing or out-of-range latitude/longitude.",
                "correction": "Use decimal degrees "
                              "(latitude -90..90, longitude -180..180)."})
    boundary, boundary_file = None, None
    for rel in sorted(files):
        if not rel.endswith(GEO_SUFFIX) \
                or _geo_logical_name(Path(rel).stem) != "boundary":
            continue
        try:
            data = json.loads((d / rel).read_text())
        except Exception:
            continue
        for f in (data.get("features") or []):
            geom = (f or {}).get("geometry") or {}
            if geom.get("type") not in ("Polygon", "MultiPolygon"):
                continue
            try:
                g = shape(geom)
            except Exception:
                continue
            if not g.is_empty and g.is_valid:
                boundary, boundary_file = geom, rel
                break
        if boundary:
            break
    return {"points": points, "unplottable": unplottable,
            "point_count": len(points),
            "boundary": boundary, "boundary_file": boundary_file}


def _weather_dated_files(d: Path, files: dict):
    """Same weather-CSV discovery rule as ingest.ingest."""
    out = []
    for p in sorted(d.rglob("*.csv")):
        rel = p.relative_to(d).as_posix()
        if rel in ("observations.csv", "surveys.csv"):
            continue
        if "weather" not in _col_tokens(p.stem):
            continue
        if rel.split("/", 1)[0] == "photos" or rel not in files:
            continue
        out.append((rel, p))
    return out


def _inline_weather_phases(row: dict) -> tuple[bool, set]:
    """Weather evidence inside one surveys.csv row, split by phase.

    Returns (has_any_weather, {"start"|"end"}). Phase comes from the same
    _weather_phase() token rule the weather-CSV parser uses, so canonical
    weather_start_*/weather_end_* columns and project-specific names like
    weather_start / weather_end are treated identically. Unphased values
    (temperature_c, weather_notes, ...) prove weather was recorded but do
    not by themselves document either endpoint.
    """
    has_any, phases = False, set()
    for k, v in row.items():
        if not str(v or "").strip():
            continue
        nk = _norm_col(k)
        if not _WEATHER_COL.search(nk):
            continue
        has_any = True
        phase = _weather_phase(nk)
        if phase:
            phases.add(phase)
    return has_any, phases


def _check_weather(d: Path, files: dict, survey_rows, survey_ids: set,
                   checks: list[dict]) -> None:
    problems = []
    by_survey: dict[str, list] = {}
    for rel, p in _weather_dated_files(d, files):
        try:
            parsed = _read_weather_csv(p)
        except Exception as e:
            problems.append(f"{rel}: unreadable weather CSV ({e})")
            continue
        for rec in parsed:
            sid = str(rec.get("survey_id") or "").strip()
            if sid:
                by_survey.setdefault(sid, []).append(rec)
            if sid and sid not in survey_ids:
                problems.append(
                    f"{rel} row {rec.get('source_row', '?')}: weather record "
                    f"references unknown survey {sid!r}")

    # Endpoint completeness for external weather CSVs: explicit phases win;
    # unphased rows fill the missing endpoints in timestamp order, exactly
    # as ingest._merge_weather infers them.
    csv_phases: dict[str, set] = {}
    for sid, recs in by_survey.items():
        phases = {r.get("phase") for r in recs
                  if r.get("phase") in ("start", "end")}
        missing = [ph for ph in ("start", "end") if ph not in phases]
        for rec in sorted((r for r in recs
                           if r.get("phase") not in ("start", "end")),
                          key=_weather_sort_key):
            if not missing:
                break
            phases.add(missing.pop(0))
        csv_phases[sid] = phases

    # Inline weather inside surveys.csv, validated by phase and metric the
    # same way: a start-only or end-only record is an incomplete endpoint.
    inline: dict[str, tuple[bool, set]] = {}
    for r in (survey_rows or []):
        sid = _row_id(r)
        if sid:
            inline[sid] = _inline_weather_phases(r)

    # Merge both evidence paths per survey, then verify each survey has
    # weather documentation for both endpoints (or none at all, which is
    # reported separately as undocumented).
    undocumented, gaps = [], []
    for sid in sorted(set(inline) | set(csv_phases)):
        has_inline, iph = inline.get(sid, (False, set()))
        phases = iph | csv_phases.get(sid, set())
        if not has_inline and sid not in csv_phases:
            undocumented.append(sid)
            continue
        missing = [ph for ph in ("start", "end") if ph not in phases]
        if missing:
            gaps.append(
                f"survey {sid}: weather evidence covers only "
                f"{'/'.join(sorted(phases)) or 'no'} endpoint(s) — missing "
                f"{', '.join(missing)}")
    if gaps:
        problems.append("Incomplete weather endpoints — " + "; ".join(gaps))
    if undocumented:
        problems.append("Surveys without weather documentation: "
                        + ", ".join(undocumented[:8])
                        + (f" (+{len(undocumented) - 8} more)"
                           if len(undocumented) > 8 else ""))

    _merge_check(checks, "weather_records", "Required evidence",
                 "Weather records", problems,
                 "Weather is documented for every survey.",
                 file="surveys.csv / weather*.csv",
                 action="Add start/end weather measurements or a weather "
                        "CSV so the timing audit can assess conditions.")


def _check_geojson(d: Path, files: dict, checks: list[dict],
                   layers: tuple | None = None):
    geo_files = [rel for rel in files if rel.endswith(GEO_SUFFIX)]
    supplied, present, problems_all = {}, {}, []
    for rel in geo_files:
        logical = _geo_logical_name(Path(rel).stem)
        present.setdefault(logical, rel)
        cid = f"geo_{logical}"
        label = GEO_LAYERS.get(logical, logical.replace("_", " "))
        try:
            data = json.loads((d / rel).read_text())
        except Exception as e:
            checks.append(_check(
                cid, "Spatial evidence", f"{label} ({rel})", "warning",
                f"{rel} is not valid JSON: {e}", file=rel,
                action="Fix or re-upload the GeoJSON file."))
            continue
        feats = data.get("features") if isinstance(data, dict) else None
        if not isinstance(data, dict) \
                or data.get("type") != "FeatureCollection" \
                or not isinstance(feats, list) or not feats:
            checks.append(_check(
                cid, "Spatial evidence", f"{label} ({rel})", "warning",
                f"{rel} is not a usable FeatureCollection.", file=rel,
                action="Re-export the layer as a GeoJSON FeatureCollection."))
            continue
        problems = []
        usable_polygons = 0
        for i, f in enumerate(feats):
            geom = f.get("geometry") if isinstance(f, dict) else None
            gtype = geom.get("type") if isinstance(geom, dict) else None
            if not gtype:
                problems.append(f"feature {i}: missing geometry")
                continue
            if gtype == "GeometryCollection" \
                    or gtype not in SUPPORTED_GEOM_TYPES:
                problems.append(f"feature {i}: unsupported geometry type "
                                f"{gtype!r}")
                continue
            try:
                g = shape(geom)
            except Exception as e:
                problems.append(f"feature {i}: unreadable geometry ({e})")
                continue
            if g.is_empty or not g.is_valid:
                problems.append(f"feature {i}: empty or invalid geometry")
                continue
            if logical == "boundary" and g.geom_type in (
                    "Polygon", "MultiPolygon"):
                usable_polygons += 1
        if logical in supplied:
            problems.append(f"ignored: {supplied[logical]} already supplies "
                            f"the {label} layer")
        supplied.setdefault(logical, rel)
        if logical == "boundary" and not usable_polygons:
            problems.append("no valid polygon feature for the site boundary")
        status = "warning" if problems else "passed"
        message = (f"{len(feats)} feature(s) validated. " + " ".join(problems)
                   if problems else
                   f"{len(feats)} feature(s) validated successfully.")
        checks.append(_check(cid, "Spatial evidence",
                             f"{label} ({Path(rel).name})", status,
                             message, file=rel,
                             action="Correct the flagged geometry and "
                                    "re-upload the file." if problems else None))

    missing = [f"{GEO_LAYERS.get(name, name.replace('_', ' '))} ({name}.geojson)"
               for name in (layers or GEO_LAYERS) if name not in present]
    _merge_check(checks, "geo_layers", "Spatial evidence",
                 "Spatial layers present", missing and
                 ["Missing optional spatial layers: " + ", ".join(missing)],
                 "All expected spatial layers are present.",
                 action="Upload the missing GeoJSON layers if the audit "
                        "should use them.")
    return supplied


def _check_photos(d: Path, files: dict, checks: list[dict]) -> None:
    photos = [rel for rel in files
              if rel.startswith("photos/")
              and Path(rel).suffix.lower() in IMAGE_SUFFIXES]
    others = [rel for rel in files
              if rel.startswith("photos/")
              and Path(rel).suffix.lower() not in IMAGE_SUFFIXES]
    problems = []
    bad_sigs = []
    if not photos:
        # Photographs are optional evidence: absence is informational,
        # not a defect — only present-but-broken files warn.
        checks.append(_check(
            "photographs", "Required evidence", "Photographs", "passed",
            "No photographs supplied (optional evidence).", file="photos/",
            action="Upload JPG, PNG, HEIC or TIFF photographs if the "
                   "audit should cite them."))
        if others:
            checks.append(_check(
                "photographs_files", "Required evidence", "Photograph files",
                "warning",
                "Unrecognised files in photos/: " + ", ".join(others[:5]),
                file="photos/",
                action="Remove non-image files or rename them with an "
                       "image extension."))
        return
    try:
        from .api import _has_image_signature  # avoid import cycle
        for rel in photos:
            suffix = Path(rel).suffix.lower()
            data = (d / rel).read_bytes()
            if not _has_image_signature(suffix, data):
                bad_sigs.append(rel)
    except Exception:
        pass  # signature check is best-effort; never block on it
    if bad_sigs:
        problems.append("Files that do not look like images: "
                        + ", ".join(bad_sigs[:5]))
    if others:
        problems.append("Unrecognised files in photos/: "
                        + ", ".join(others[:5]))
    _merge_check(checks, "photographs", "Required evidence", "Photographs",
                 problems, f"{len(photos)} photograph(s) found.",
                 file="photos/",
                 action="Replace files that fail image validation.")


def _check_file_health(skipped: list, checks: list[dict]) -> None:
    """Oversized/symlinked files. Required-file problems are blockers."""
    problems, blockers = [], []
    required = {"project.json", "surveys.csv", "observations.csv"}
    for kind, rel in skipped:
        msg = (f"{rel} is a symlink and will be skipped" if kind == "symlink"
               else f"{rel} exceeds the "
                    f"{config.MAX_FILE_BYTES // (1024 * 1024)} MB ingestion "
                    "limit and will be skipped")
        if kind == "oversized" and Path(rel).name in required:
            blockers.append(msg + " — required evidence cannot be audited")
        else:
            problems.append(msg)
    for b in blockers:
        checks.append(_check("file_health", "File inventory", "File health",
                             "blocker", b, file=None,
                             action="Replace the file with a smaller, "
                                    "non-symlink copy."))
    _merge_check(checks, "file_health_optional", "File inventory",
                 "Optional file health", problems,
                 "No oversized or symlinked optional files.")


def inspect_project(project: str) -> dict:
    """Read-only readiness inspection of a project folder.

    Returns the contract documented in the module docstring; never raises
    for bad evidence — problems are reported as checks instead.
    """
    d = project_dir(project)
    checks: list[dict] = []

    files, skipped, manifest_sha = _inventory(d)

    # ---- project configuration -------------------------------------
    meta = _check_project_json(d, checks)
    _check_report(d, meta, files, checks)

    try:
        module = module_for_meta(meta or {})
    except ValueError:
        module = module_for_meta({})  # already reported as a blocker above
    if module.experimental:
        return _inspect_module(project, d, module, files, skipped,
                               manifest_sha, checks)

    # ---- required tabular evidence ---------------------------------
    survey_res = _check_csv(d, files, "surveys.csv", SURVEY_REQUIRED,
                            "survey", "surveys_csv", "Survey register (surveys.csv)",
                            checks)
    obs_res = _check_csv(d, files, "observations.csv", OBS_REQUIRED,
                         "observation", "observations_csv",
                         "Observation register (observations.csv)", checks)
    survey_rows = survey_res[0] if survey_res else None
    obs_rows = obs_res[0] if obs_res else None
    survey_ids = {_row_id(r) for r in (survey_rows or []) if _row_id(r)}

    # ---- data diagnostics ------------------------------------------
    diagnostics: list[dict] = []
    _check_record_integrity(survey_rows, obs_rows, checks)
    _check_surveys_meta(survey_rows, checks)
    _check_references(survey_rows, obs_rows, checks)
    _check_coordinates(obs_rows, checks)
    _check_field_types(survey_rows, obs_rows, checks, diagnostics)

    # ---- optional evidence ------------------------------------------
    _check_weather(d, files, survey_rows, survey_ids, checks)
    _check_geojson(d, files, checks)
    _check_photos(d, files, checks)

    return _finish(project, d, files, skipped, manifest_sha, checks,
                   diagnostics, obs_rows)


def _inspect_module(project, d, module, files, skipped, manifest_sha, checks):
    """Readiness for non-NBW modules: required tables, columns and geography.
    Record linkage is assessed by the module's audit checks."""
    obs_rows = []
    for spec in module.tables:
        cid = f"{spec.kind}_csv"
        title = f"{spec.kind.replace('_', ' ').title()} ({spec.filename})"
        if spec.optional and spec.filename not in files:
            continue
        if spec.filename not in files:
            checks.append(_check(
                cid, "Required evidence", title, "blocker",
                f"{spec.filename} is missing or too large.", file=spec.filename,
                action=f"Upload {spec.filename}."))
            continue
        try:
            rows, _ = _read_table(d / spec.filename, set(spec.required),
                                  spec.kind, spec.aliases)
        except Exception as e:
            checks.append(_check(
                cid, "Required evidence", title, "blocker",
                f"{spec.filename} could not be parsed: {e}", file=spec.filename,
                action=f"Fix {spec.filename} and re-upload it."))
            continue
        if spec.kind == "observation":
            obs_rows = rows
        checks.append(_check(
            cid, "Required evidence", title,
            "passed" if rows else "blocker",
            f"{len(rows)} records parsed from {spec.filename}.",
            file=spec.filename,
            action=None if rows else f"Add data rows to {spec.filename}."))
    _check_geojson(d, files, checks, module.geo_layers)
    _check_photos(d, files, checks)
    checks.append(_check(
        "module_status", "Project configuration", "Survey module status",
        "warning", f"{module.display_name} is a prototype: its rulebook has no "
        "ecologist sign-off and protocol conditions are not assessed.",
        action="Do not rely on this audit professionally."))
    return _finish(project, d, files, skipped, manifest_sha, checks, [],
                   obs_rows)


def _finish(project, d, files, skipped, manifest_sha, checks, diagnostics,
            obs_rows) -> dict:
    # ---- file health + inventory ------------------------------------
    _check_file_health(skipped, checks)
    _check_file_history(project, files, checks, diagnostics)
    total_bytes = sum(f["bytes"] for f in files.values())
    checks.append(_check(
        "file_inventory", "File inventory", "File inventory", "passed",
        f"{len(files)} file(s) inventoried "
        f"({total_bytes / (1024 * 1024):.1f} MB); manifest sha256 "
        f"{manifest_sha[:16]}…"))

    counts = {"passed": 0, "warnings": 0, "blockers": 0}
    for c in checks:
        key = {"passed": "passed", "warning": "warnings",
               "blocker": "blockers"}[c["status"]]
        counts[key] += 1
    status = ("blocked" if counts["blockers"]
              else "ready_with_warnings" if counts["warnings"] else "ready")
    return {
        "project": project,
        "status": status,
        "checked_at": datetime.now(timezone.utc).isoformat()
                     .replace("+00:00", "Z"),
        "manifest_sha256": manifest_sha,
        "summary": counts,
        "checks": checks,
        "diagnostics": diagnostics,
        "spatial_preview": _spatial_preview(d, files, obs_rows),
        "files": [{"path": rel, **info}
                  for rel, info in sorted(files.items())],
    }


def current_manifest_sha256(project: str) -> str:
    """Return the current evidence manifest digest without starting an
    audit or writing project/run state.

    Uses the same inventory and hashing rules as inspect_project(), so the
    digest matches what readiness and audit ingestion record.
    """
    d = project_dir(project)
    _, _, digest = _inventory(d)
    return digest
