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
import zipfile
from pathlib import Path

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
_IMAGE_SCAN_BYTES = 2 * 1024 * 1024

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


def _text_has_coordinates(text: str) -> bool:
    return bool(_COORD_WORD.search(text) or _COORD_PAIR.search(text))


def _pdf_has_coordinates(path) -> bool:
    """Scan extracted PDF text; fail closed when the file is unreadable."""
    try:
        import pymupdf
        doc = pymupdf.open(str(path))
        try:
            text = "\n".join(page.get_text() for page in doc)
        finally:
            doc.close()
    except Exception:
        return True
    return _text_has_coordinates(text)


def _docx_has_coordinates(path) -> bool:
    """Scan DOCX paragraph and table text; fail closed on errors."""
    try:
        import docx
        document = docx.Document(str(path))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                for cell in row.cells:
                    parts.append(cell.text)
    except Exception:
        return True
    return _text_has_coordinates("\n".join(parts))


def _geo_xml_has_coordinates(path) -> bool:
    """Scan GPX/KML XML for coordinate tags; fail closed on errors."""
    try:
        text = Path(path).read_bytes().decode("utf-8", "replace")
    except OSError:
        return True
    return _text_has_coordinates(text)


def _kmz_has_coordinates(path) -> bool:
    """Scan the KML/XML members inside a KMZ archive."""
    try:
        with zipfile.ZipFile(path) as zf:
            for info in zf.infolist():
                if info.file_size > 64 * 1024 * 1024:
                    continue
                if not info.filename.lower().endswith((".kml", ".xml")):
                    continue
                text = zf.read(info).decode("utf-8", "replace")
                if _text_has_coordinates(text):
                    return True
    except Exception:
        return True
    return False


def _exif_gps_present(buf: bytes) -> bool:
    """Minimal EXIF/TIFF parse: True when GPS latitude+longitude tags exist.

    Accepts a JPEG APP1 payload (``Exif\\0\\0`` prefix), a bare TIFF header
    (as found in .tif/.tiff files and PNG eXIf chunks) or a PNG buffer
    scanned for its eXIf chunk.
    """
    i = buf.find(b"Exif\x00\x00")
    tiff = buf[i + 6:] if i >= 0 else buf
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        return False
    little = tiff[:2] == b"II"

    def u16(o: int) -> int:
        return int.from_bytes(tiff[o:o + 2], "little" if little else "big")

    def u32(o: int) -> int:
        return int.from_bytes(tiff[o:o + 4], "little" if little else "big")

    def entries(off: int) -> dict:
        out = {}
        for k in range(min(u16(off), 512)):
            e = off + 2 + k * 12
            if e + 12 > len(tiff):
                break
            out[u16(e)] = u32(e + 8)
        return out

    try:
        if u16(2) != 42:  # TIFF magic
            return False
        # IFD0 tag 0x8825 (GPSInfo) holds the offset of the GPS IFD.
        gps_ifd = entries(u32(4)).get(0x8825)
        if gps_ifd is None:
            return False
        gps = entries(gps_ifd)
        # GPSLatitude (2) and GPSLongitude (4) must both be present.
        return 2 in gps and 4 in gps
    except Exception:
        return False


def _image_has_coordinates(path, suffix: str, raw: bytes) -> bool:
    """Check image EXIF metadata for GPS coordinates."""
    try:
        if suffix == ".png":
            i = raw.find(b"eXIf")
            if i < 0:
                return False
            buf = raw[i + 4:]
        elif suffix == ".webp":
            # WebP stores EXIF in a RIFF 'EXIF' chunk (4-byte size then
            # bare TIFF data); GPS metadata there is just as sensitive
            # as JPEG EXIF. An EXIF chunk we cannot parse fails closed.
            i = raw.find(b"EXIF")
            if i < 0:
                return False
            buf = raw[i + 8:]
            if len(buf) < 8 or buf[:2] not in (b"II", b"MM"):
                return True
        else:
            # JPEG APP1 / TIFF headers sit at the start of the file.
            with open(path, "rb") as fh:
                buf = fh.read(_IMAGE_SCAN_BYTES)
        return _exif_gps_present(buf)
    except OSError:
        return True


def file_may_contain_coordinates(path, suffix: str) -> bool:
    """Best-effort detection of precise coordinates in a source file.

    Text formats (CSV/JSON/GeoJSON/TXT/MD) are scanned directly. Supported
    binary formats are inspected: PDF text (PyMuPDF), DOCX text
    (python-docx), GPX/KML/KMZ XML and image EXIF GPS metadata. Anything
    that cannot be inspected — unknown binary formats, corrupt files,
    missing parser libraries — is treated as coordinate-bearing so the
    original file stays restricted to precise-location holders.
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
                _text_has_coordinates(text)
        except Exception:
            return False
    if suffix in (".txt", ".md"):
        return _text_has_coordinates(raw.decode("utf-8", "replace"))
    if suffix == ".pdf":
        return _pdf_has_coordinates(path)
    if suffix == ".docx":
        return _docx_has_coordinates(path)
    if suffix in (".gpx", ".kml"):
        return _geo_xml_has_coordinates(path)
    if suffix == ".kmz":
        return _kmz_has_coordinates(path)
    if suffix in (".jpg", ".jpeg", ".png", ".tif", ".tiff", ".webp"):
        return _image_has_coordinates(path, suffix, raw)
    # Fallback for unrecognised suffixes: text-like payloads get the
    # standard scan; binary content we cannot inspect fails closed.
    # NUL bytes mark binary content even when it happens to be valid
    # UTF-8 (e.g. fixed-width records), so check before decoding.
    if b"\x00" in raw[:8192]:
        return True
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return True
    return _text_has_coordinates(text)
