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
# Text locations (pond and refuge grid references) cannot be rounded.
MASKED_KEYS = {"grid_reference", "grid_ref", "osgb_grid_ref"}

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
            elif k.lower() in MASKED_KEYS and v:
                out[k] = "[redacted]"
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
        # Malformed or oversized CSV — cannot prove it is coordinate-free,
        # so treat it as coordinate-bearing (fail closed).
        return True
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


def redact_text(text: str) -> str:
    """Coarsely remove coordinate pairs embedded in free-text narratives.

    Structured coordinate fields are handled by ``redact``. This companion
    protects quoted passages, model reasoning and reviewer notes that may
    repeat a precise lat/lon pair as prose.
    """
    if not isinstance(text, str):
        return text
    return _COORD_PAIR.sub("[precise coordinates redacted]", text)


def _pdf_has_coordinates(path) -> bool:
    """Scan extracted PDF text and embedded images; fail closed when the
    file or any embedded image is unreadable."""
    try:
        import pymupdf
        doc = pymupdf.open(str(path))
        try:
            text = "\n".join(page.get_text() for page in doc)
            if _text_has_coordinates(text):
                return True
            return _pdf_images_have_coordinates(doc)
        finally:
            doc.close()
    except Exception:
        return True


def _pdf_images_have_coordinates(doc) -> bool:
    """Check every embedded image in an open PyMuPDF document for EXIF
    GPS metadata. An image that cannot be extracted fails closed."""
    seen = set()
    for page in doc:
        try:
            images = page.get_images(full=True)
        except Exception:
            return True
        for img in images:
            xref = img[0]
            if xref in seen:
                continue
            seen.add(xref)
            try:
                info = doc.extract_image(xref)
                data = info.get("image") or b""
            except Exception:
                return True
            if not data:
                return True
            if _embedded_image_scan(data):
                return True
    return False


def _docx_has_coordinates(path) -> bool:
    """Scan DOCX paragraph/table text and embedded media for coordinates;
    fail closed on errors."""
    try:
        import docx
        document = docx.Document(str(path))
        parts = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                for cell in row.cells:
                    parts.append(cell.text)
        if _text_has_coordinates("\n".join(parts)):
            return True
    except Exception:
        return True
    # DOCX is a ZIP package; embedded photos live under word/media/.
    try:
        with zipfile.ZipFile(path) as zf:
            for name in zf.namelist():
                if not name.lower().startswith("word/media/"):
                    continue
                info = zf.getinfo(name)
                if info.file_size > 64 * 1024 * 1024:
                    return True
                if _embedded_image_scan(zf.read(name)):
                    return True
    except Exception:
        return True
    return False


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

    Raises ValueError when EXIF/TIFF data is present but malformed —
    callers must treat that as uninspectable and fail closed.
    """
    i = buf.find(b"Exif\x00\x00")
    tiff = buf[i + 6:] if i >= 0 else buf
    if len(tiff) < 8 or tiff[:2] not in (b"II", b"MM"):
        raise ValueError("no TIFF header in EXIF payload")
    little = tiff[:2] == b"II"

    def u16(o: int) -> int:
        return int.from_bytes(tiff[o:o + 2], "little" if little else "big")

    def u32(o: int) -> int:
        return int.from_bytes(tiff[o:o + 4], "little" if little else "big")

    def entries(off: int) -> dict:
        if off < 0 or off + 2 > len(tiff):
            raise ValueError("IFD offset out of range")
        out = {}
        for k in range(min(u16(off), 512)):
            e = off + 2 + k * 12
            if e + 12 > len(tiff):
                raise ValueError("truncated IFD entries")
            out[u16(e)] = u32(e + 8)
        return out

    if u16(2) != 42:  # TIFF magic
        raise ValueError("bad TIFF magic")
    # IFD0 tag 0x8825 (GPSInfo) holds the offset of the GPS IFD.
    gps_ifd = entries(u32(4)).get(0x8825)
    if gps_ifd is None:
        return False
    gps = entries(gps_ifd)
    # GPSLatitude (2) and GPSLongitude (4) must both be present.
    return 2 in gps and 4 in gps


_OCR_AVAILABLE: bool | None = None
_PIXEL_SCAN_MAX_BYTES = 64 * 1024 * 1024
_OCR_MAX_DIM = 2200


def _ocr_available() -> bool:
    """True when pytesseract and a tesseract binary are usable."""
    global _OCR_AVAILABLE
    if _OCR_AVAILABLE is None:
        try:
            import pytesseract
            pytesseract.get_tesseract_version()
            _OCR_AVAILABLE = True
        except Exception:
            _OCR_AVAILABLE = False
    return _OCR_AVAILABLE


def _ocr_text(data: bytes) -> str | None:
    """OCR text from an image blob.

    Returns None when OCR is unavailable or the blob cannot be decoded —
    callers must treat None as 'uninspectable' and fail closed.
    """
    if len(data) > _PIXEL_SCAN_MAX_BYTES or not _ocr_available():
        return None
    try:
        import io
        import pytesseract
        from PIL import Image
        img = Image.open(io.BytesIO(data))
        # Multi-frame formats (TIFF scans) are OCR'd frame by frame —
        # coordinates on any page count.
        pages = []
        for i in range(getattr(img, "n_frames", 1)):
            img.seek(i)
            frame = img.convert("L")
            frame.thumbnail((_OCR_MAX_DIM, _OCR_MAX_DIM))
            pages.append(pytesseract.image_to_string(frame))
        return "\n".join(pages)
    except Exception:
        return None


def _pixels_may_contain_coordinates(data: bytes) -> bool:
    """Pixel content can carry burned-in coordinates (annotated photos,
    map screenshots, field sheets) that no metadata parser can see.

    The blob is OCR-inspected when tesseract is installed; when OCR is
    unavailable or the image cannot be decoded it is uninspectable and
    fails closed — the same policy as every other unreadable format.
    """
    text = _ocr_text(data)
    if text is None:
        return True
    return _text_has_coordinates(text)


def _image_has_coordinates(path, suffix: str) -> bool:
    """Check an image file for coordinates.

    EXIF GPS metadata is checked first, but clean or absent EXIF does
    not clear the file: coordinates can be burned into the pixels
    themselves, so the image content is OCR-inspected as well. Anything
    uninspectable fails closed.
    """
    try:
        path = Path(path)
        # The whole file is needed anyway for the pixel check, so read
        # it once (size-capped) — this also means EXIF chunks are found
        # wherever they sit, not just in the first scan window.
        if path.stat().st_size > _PIXEL_SCAN_MAX_BYTES:
            return True
        data = path.read_bytes()
    except OSError:
        return True
    try:
        if suffix == ".png":
            i = data.find(b"eXIf")
            buf = data[i + 4:] if i >= 0 else b""
        elif suffix == ".webp":
            # WebP stores EXIF in a RIFF 'EXIF' chunk (4-byte size then
            # bare TIFF data); GPS metadata there is just as sensitive
            # as JPEG EXIF. An EXIF chunk we cannot parse fails closed.
            i = data.find(b"EXIF")
            if i < 0:
                buf = b""
            else:
                buf = data[i + 8:]
                if len(buf) < 8 or buf[:2] not in (b"II", b"MM"):
                    return True
        else:
            # JPEG APP1 / TIFF headers sit at the start of the file.
            buf = data[:_IMAGE_SCAN_BYTES]
        has_payload = bool(buf) and (buf.find(b"Exif\x00\x00") >= 0
                                     or buf[:2] in (b"II", b"MM"))
        if has_payload:
            if _exif_gps_present(buf):
                return True
        elif suffix in (".tif", ".tiff"):
            # A file claiming to be TIFF must start with TIFF magic;
            # anything else is uninspectable and fails closed.
            return True
        # EXIF is clean or absent — the pixels themselves may still carry
        # coordinates, so inspect the image content.
        return _pixels_may_contain_coordinates(data)
    except (OSError, ValueError):
        return True


def _embedded_image_scan(data: bytes) -> bool:
    """Coordinate check for an embedded image blob (PDF/DOCX media).

    EXIF GPS metadata is checked first; clean metadata does not clear
    the blob because coordinates can be burned into the pixels. Raster
    content is OCR-inspected when tesseract is available; blobs that
    cannot be decoded as images are uninspectable and fail closed.
    """
    try:
        if len(data) >= 2 and (data.find(b"Exif\x00\x00") >= 0
                               or data[:2] in (b"II", b"MM")):
            if _exif_gps_present(data):
                return True
        elif data[:8] == b"\x89PNG\r\n\x1a\n":
            i = data.find(b"eXIf")
            if i >= 0 and _exif_gps_present(data[i + 4:]):
                return True
        elif data[:4] == b"RIFF" and data[8:12] == b"WEBP":
            i = data.find(b"EXIF")
            if i >= 0:
                buf = data[i + 8:]
                if len(buf) < 8 or buf[:2] not in (b"II", b"MM"):
                    return True
                if _exif_gps_present(buf):
                    return True
        return _pixels_may_contain_coordinates(data)
    except Exception:
        return True


# Scan verdicts are cached per (path, size, mtime): image OCR is
# expensive and the /source/ endpoint re-checks the same files on every
# request. Bounded so long-running servers do not grow without limit.
_SCAN_CACHE: dict = {}
_SCAN_CACHE_MAX = 128


def file_may_contain_coordinates(path, suffix: str) -> bool:
    """Best-effort detection of precise coordinates in a source file.

    Text formats (CSV/JSON/GeoJSON/TXT/MD) are scanned directly. Supported
    binary formats are inspected: PDF text and embedded images (PyMuPDF),
    DOCX text and embedded media (python-docx), GPX/KML/KMZ XML, and
    image EXIF GPS metadata plus OCR of the pixels themselves when a
    tesseract installation is available. Anything that cannot be
    inspected — unknown binary formats, corrupt files, missing parser
    libraries, undecodable images — is treated as coordinate-bearing so
    the original file stays restricted to precise-location holders.
    """
    try:
        st = Path(path).stat()
        key = (str(path), st.st_size, st.st_mtime_ns)
    except OSError:
        key = None
    if key is not None and key in _SCAN_CACHE:
        return _SCAN_CACHE[key]
    result = _scan_file(path, suffix)
    if key is not None:
        _SCAN_CACHE[key] = result
        if len(_SCAN_CACHE) > _SCAN_CACHE_MAX:
            _SCAN_CACHE.pop(next(iter(_SCAN_CACHE)))
    return result


def _scan_file(path, suffix: str) -> bool:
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
            return True
    if suffix in (".json", ".geojson"):
        try:
            # Scan incrementally: a truncated read may still parse enough,
            # but a payload that cannot be parsed at all fails closed —
            # we cannot prove it is coordinate-free.
            text = raw.decode("utf-8", "replace")
            return _json_has_coordinates(json.loads(text)) or \
                _text_has_coordinates(text)
        except Exception:
            return True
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
        return _image_has_coordinates(path, suffix)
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
