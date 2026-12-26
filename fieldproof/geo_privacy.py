"""Protection of precise ecological locations (bat observations, survey
coordinates) for callers without the ``evidence.precise_locations``
permission.

Two complementary mechanisms:

- ``redact`` coarsens coordinate values (~1 km grid) inside API payloads.
- ``file_may_contain_coordinates`` detects coordinate-bearing source
  files so the source-file endpoint can refuse them outright.

Site- and habitat-level geography (boundaries, habitat polygons, survey
routes) is deliberately left intact — it is needed for ecological review
and is far less sensitive than exact observation points.
"""
import csv
import io
import json
import math
import re

from .auth import permissions as perms

# Object keys whose numeric values are precise coordinates.
PRECISE_KEYS = {
    "lat", "latitude", "lon", "lng", "long", "longitude",
    "easting", "northing", "utm_easting", "utm_northing",
    "osgb_easting", "osgb_northing", "x_coord", "y_coord",
}

# ~1.1 km grid — enough to show a general area, not a roost or transect point.
REDACT_DECIMALS = 2

_SCAN_BYTES = 512 * 1024
_CSV_ROWS_SCANNED = 500

_COORD_HEADER = re.compile(
    r"(?i)(^|[^a-z0-9])(lat|latitude|lon|lng|long|longitude|easting|"
    r"northing|utm_easting|utm_northing|osgb_easting|osgb_northing|"
    r"grid_?ref)([^a-z0-9]|$)")
# Decimal-degree pair, e.g. "52.1234, -1.5678" or "52.1234 -1.5678".
_COORD_PAIR = re.compile(
    r"-?\d{1,3}\.\d{3,}\s*[,;]\s*-?\d{1,3}\.\d{3,}")
_COORD_WORD = re.compile(
    r"(?i)\b(lat|latitude|lon|lng|longitude|easting|northing|"
    r"grid_?ref|osgb)\b")


def identity_allows_precise(identity: dict) -> bool:
    """True when the caller may see precise ecological locations."""
    if "evidence.precise_locations" not in \
            (identity.get("permissions") or set()):
        return False
    if identity.get("is_user") and not perms.credential_allows(
            identity, "evidence.precise_locations"):
        return False
    return True


def _round(value):
    try:
        f = float(value)
    except (TypeError, ValueError):
        return value
    if not math.isfinite(f):
        return value
    return round(f, REDACT_DECIMALS)


def redact(obj, _depth: int = 0):
    """Return a copy of `obj` with precise coordinate values coarsened.

    Only scalar values under known coordinate keys are touched; geometry
    arrays are handled by the map/trace builders, which call
    ``redact_position`` directly.
    """
    if _depth > 12:
        return obj
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            if k.lower() in PRECISE_KEYS and v is not None \
                    and not isinstance(v, bool):
                out[k] = _round(v)
            else:
                out[k] = redact(v, _depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        return [redact(v, _depth + 1) for v in obj]
    return obj


def redact_position(position):
    """Coarsen a GeoJSON position [lon, lat(, alt)]."""
    if not isinstance(position, (list, tuple)):
        return position
    out = list(position)
    for i in range(min(2, len(out))):
        if isinstance(out[i], (int, float)) \
                and not isinstance(out[i], bool):
            out[i] = _round(out[i])
    return out


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def _csv_has_coordinates(text: str) -> bool:
    try:
        rows = list(csv.reader(io.StringIO(text)))
    except csv.Error:
        return False
    if not rows:
        return False
    header = rows[0]
    if any(_COORD_HEADER.search(str(h) or "") for h in header):
        return True
    # Fallback: look for adjacent columns that consistently hold plausible
    # latitude/longitude pairs. Both values must carry a fractional part —
    # integer columns (counts, temperatures, durations) are never
    # coordinates.
    body = [r for r in rows[1:_CSV_ROWS_SCANNED + 1] if r]
    if len(body) < 3:
        return False
    width = max(len(r) for r in body)
    for col in range(width - 1):
        hits = 0
        for r in body:
            if col + 1 >= len(r):
                continue
            sa, sb = str(r[col]).strip(), str(r[col + 1]).strip()
            if "." not in sa and "e" not in sa.lower():
                continue
            if "." not in sb and "e" not in sb.lower():
                continue
            try:
                a, b = float(sa), float(sb)
            except (TypeError, ValueError):
                continue
            if -90 <= a <= 90 and -180 <= b <= 180 \
                    and (abs(a) > 1e-6 or abs(b) > 1e-6):
                hits += 1
        if hits >= max(3, int(0.6 * len(body))):
            return True
    return False


def _json_has_coordinates(obj, _depth: int = 0) -> bool:
    if _depth > 14:
        return False
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            if kl in PRECISE_KEYS or kl == "coordinates":
                return True
            if _json_has_coordinates(v, _depth + 1):
                return True
        return False
    if isinstance(obj, list):
        return any(_json_has_coordinates(v, _depth + 1) for v in obj)
    return False


def file_may_contain_coordinates(path, suffix: str) -> bool:
    """Best-effort detection of precise coordinates in a source file.

    Text formats (CSV/JSON/GeoJSON/TXT/MD) are scanned directly. Binary
    formats (PDF, DOCX, images) cannot be inspected cheaply and are treated
    as non-coordinate-bearing here — precise observation *markers* in
    reports and maps are gated separately.
    """
    suffix = (suffix or "").lower()
    try:
        with open(path, "rb") as fh:
            raw = fh.read(_SCAN_BYTES)
    except OSError:
        return False
    if suffix == ".csv":
        try:
            return _csv_has_coordinates(raw.decode("utf-8", "replace"))
        except Exception:
            return False
    if suffix in (".json", ".geojson"):
        try:
            # Scan incrementally: a truncated read may still parse enough,
            # but fall back to a text scan when it does not.
            text = raw.decode("utf-8", "replace")
            return _json_has_coordinates(json.loads(text)) or \
                bool(_COORD_WORD.search(text) or _COORD_PAIR.search(text))
        except Exception:
            return False
    if suffix in (".txt", ".md"):
        text = raw.decode("utf-8", "replace")
        return bool(_COORD_WORD.search(text) or _COORD_PAIR.search(text))
    return False
