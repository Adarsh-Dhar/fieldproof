"""Unit tests for geo_privacy.file_may_contain_coordinates.

Binary source files must not bypass coordinate detection: PDF text,
DOCX text, GPX/KML/KMZ XML and image EXIF GPS metadata are all inspected,
and anything uninspectable fails closed (treated as coordinate-bearing).
"""
import struct
import zipfile

import pytest

from fieldproof import geo_privacy


def _write(tmp_path, name, data: bytes):
    p = tmp_path / name
    p.write_bytes(data)
    return p


def _tiff_with_gps() -> bytes:
    """Minimal little-endian TIFF whose IFD0 points at a GPS IFD."""
    ifd0 = struct.pack("<H", 1)
    ifd0 += struct.pack("<HHII", 0x8825, 4, 1, 26)  # GPSInfo -> offset 26
    ifd0 += struct.pack("<I", 0)
    gps = struct.pack("<H", 2)
    gps += struct.pack("<HHII", 2, 5, 3, 0)   # GPSLatitude
    gps += struct.pack("<HHII", 4, 5, 3, 0)   # GPSLongitude
    gps += struct.pack("<I", 0)
    return b"II" + struct.pack("<H", 42) + struct.pack("<I", 8) + ifd0 + gps


def _jpeg_with_exif_gps() -> bytes:
    payload = b"Exif\x00\x00" + _tiff_with_gps()
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return b"\xff\xd8" + app1 + b"\xff\xd9"


def _has(path) -> bool:
    return geo_privacy.file_may_contain_coordinates(path, path.suffix)


# ------------------------------------------------------------------ PDF ----

def test_pdf_text_with_coordinates_detected(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    p = tmp_path / "report.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Bat survey at 52.1234, -1.5678")
    doc.save(str(p))
    doc.close()
    assert _has(p) is True


def test_pdf_without_coordinates_allowed(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    p = tmp_path / "report.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "General ecology notes")
    doc.save(str(p))
    doc.close()
    assert _has(p) is False


def test_corrupt_pdf_fails_closed(tmp_path):
    p = _write(tmp_path, "broken.pdf", b"\x00\x01\x02not a pdf at all")
    assert _has(p) is True


# ----------------------------------------------------------------- DOCX ----

def test_docx_with_coordinates_detected(tmp_path):
    docx = pytest.importorskip("docx")
    p = tmp_path / "notes.docx"
    d = docx.Document()
    d.add_paragraph("Transect origin latitude 52.1234 longitude -1.5678")
    d.save(str(p))
    assert _has(p) is True


def test_docx_without_coordinates_allowed(tmp_path):
    docx = pytest.importorskip("docx")
    p = tmp_path / "notes.docx"
    d = docx.Document()
    d.add_paragraph("General habitat commentary, no positions recorded")
    d.save(str(p))
    assert _has(p) is False


# ------------------------------------------------------------------ GPX ----

def test_gpx_with_trackpoints_detected(tmp_path):
    p = _write(tmp_path, "track.gpx",
               b'<?xml version="1.0"?><gpx><trkpt lat="52.1234" '
               b'lon="-1.5678"></trkpt></gpx>')
    assert _has(p) is True


def test_kml_with_placemark_detected(tmp_path):
    p = _write(tmp_path, "sites.kml",
               b'<?xml version="1.0"?><kml><Placemark><Point>'
               b'<coordinates>-1.5678,52.1234,0</coordinates>'
               b"</Point></Placemark></kml>")
    assert _has(p) is True


def test_kmz_with_embedded_kml_detected(tmp_path):
    p = tmp_path / "sites.kmz"
    with zipfile.ZipFile(p, "w") as zf:
        zf.writestr("doc.kml",
                    "<kml><Placemark><coordinates>"
                    "-1.5678,52.1234,0</coordinates></Placemark></kml>")
    assert _has(p) is True


# ---------------------------------------------------------------- images ---

def test_jpeg_exif_gps_detected(tmp_path):
    p = _write(tmp_path, "photo.jpg", _jpeg_with_exif_gps())
    assert _has(p) is True


def test_jpeg_without_exif_gps_allowed(tmp_path):
    p = _write(tmp_path, "photo.jpg", b"\xff\xd8\xff\xd9")
    assert _has(p) is False


def test_png_without_exif_allowed(tmp_path):
    # minimal PNG signature + IHDR-less body: no eXIf chunk present
    p = _write(tmp_path, "pic.png",
               b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    assert _has(p) is False


def _webp_with_exif_gps() -> bytes:
    tiff = _tiff_with_gps()
    body = b"WEBP" + b"EXIF" + struct.pack("<I", len(tiff)) + tiff
    return b"RIFF" + struct.pack("<I", len(body)) + body


def test_webp_exif_gps_detected(tmp_path):
    p = _write(tmp_path, "photo.webp", _webp_with_exif_gps())
    assert _has(p) is True


def test_webp_without_exif_allowed(tmp_path):
    body = b"WEBP" + b"VP8 " + struct.pack("<I", 4) + b"\x00" * 4
    p = _write(tmp_path, "photo.webp",
               b"RIFF" + struct.pack("<I", len(body)) + body)
    assert _has(p) is False


def test_webp_malformed_exif_fails_closed(tmp_path):
    body = b"WEBP" + b"EXIF" + struct.pack("<I", 4) + b"junk"
    p = _write(tmp_path, "photo.webp",
               b"RIFF" + struct.pack("<I", len(body)) + body)
    assert _has(p) is True


# ------------------------------------------------------- fail-closed cases -

def test_unknown_binary_fails_closed(tmp_path):
    p = _write(tmp_path, "firmware.bin", b"\x00\x01\x02\x03binary\x00blob")
    assert _has(p) is True


def test_uninspectable_suffix_fails_closed(tmp_path):
    p = _write(tmp_path, "data.heic", b"\x00\x00\x00\x18ftypheic" + b"\x00" * 32)
    assert _has(p) is True


def test_text_like_unknown_suffix_still_scanned(tmp_path):
    clean = _write(tmp_path, "notes.dat", b"plain text notes, no positions")
    assert _has(clean) is False
    coords = _write(tmp_path, "notes2.dat",
                    b"surveyed at 52.1234, -1.5678")
    assert _has(coords) is True
