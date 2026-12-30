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


@pytest.fixture()
def no_ocr(monkeypatch):
    """Simulate a deployment without tesseract: pixels are uninspectable."""
    geo_privacy._SCAN_CACHE.clear()
    monkeypatch.setattr(geo_privacy, "_ocr_text", lambda data: None)


@pytest.fixture()
def clean_ocr(monkeypatch):
    """Simulate working OCR that finds no coordinate text."""
    geo_privacy._SCAN_CACHE.clear()
    monkeypatch.setattr(
        geo_privacy, "_ocr_text", lambda data: "site photo, no text")


@pytest.fixture()
def coord_ocr(monkeypatch):
    """Simulate working OCR that reads burned-in coordinates."""
    geo_privacy._SCAN_CACHE.clear()
    monkeypatch.setattr(
        geo_privacy, "_ocr_text",
        lambda data: "surveyed at 52.1234, -1.5678")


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


def test_jpeg_without_exif_fails_closed_without_ocr(tmp_path, no_ocr):
    """No EXIF and no OCR -> pixels cannot be inspected -> restricted."""
    p = _write(tmp_path, "photo.jpg", b"\xff\xd8\xff\xd9")
    assert _has(p) is True


def test_jpeg_without_exif_allowed_when_ocr_clean(tmp_path, clean_ocr):
    p = _write(tmp_path, "photo.jpg", b"\xff\xd8\xff\xd9")
    assert _has(p) is False


def test_jpeg_burned_in_coordinates_detected_by_ocr(tmp_path, coord_ocr):
    """Coordinates printed into the pixels (no EXIF) are caught by OCR."""
    p = _write(tmp_path, "map.jpg", b"\xff\xd8\xff\xd9")
    assert _has(p) is True


def test_png_without_exif_fails_closed_without_ocr(tmp_path, no_ocr):
    p = _write(tmp_path, "pic.png",
               b"\x89PNG\r\n\x1a\n" + b"\x00" * 64)
    assert _has(p) is True


def test_png_without_exif_allowed_when_ocr_clean(tmp_path, clean_ocr):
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


def test_webp_without_exif_fails_closed_without_ocr(tmp_path, no_ocr):
    body = b"WEBP" + b"VP8 " + struct.pack("<I", 4) + b"\x00" * 4
    p = _write(tmp_path, "photo.webp",
               b"RIFF" + struct.pack("<I", len(body)) + body)
    assert _has(p) is True


def test_webp_without_exif_allowed_when_ocr_clean(tmp_path, clean_ocr):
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


# ------------------------------------------------- fail-closed parsing ----

def test_malformed_json_fails_closed(tmp_path):
    """Truncated/invalid JSON cannot be proven coordinate-free."""
    p = _write(tmp_path, "data.json",
               b'{"latitude": 52.1234, "longitude": -1.5678, "x": ')
    assert _has(p) is True
    # Even without coordinate-looking text, unparseable JSON is withheld.
    p2 = _write(tmp_path, "data2.json", b'{"a": [1, 2,')
    assert _has(p2) is True


def test_valid_json_still_classified(tmp_path):
    clean = _write(tmp_path, "ok.json", b'{"name": "site", "value": 3}')
    assert _has(clean) is False
    coords = _write(tmp_path, "ok2.json",
                    b'{"point": {"latitude": 52.1, "longitude": -1.5}}')
    assert _has(coords) is True


def test_oversized_csv_field_fails_closed(tmp_path):
    """A CSV cell exceeding the parser's field-size limit raises
    csv.Error — it must be treated as coordinate-bearing, not allowed."""
    p = _write(tmp_path, "broken2.csv",
               b"lat,lon\n" + b"9" * 200_000 + b",-1.0")
    assert _has(p) is True


def test_malformed_jpeg_exif_fails_closed(tmp_path):
    payload = b"Exif\x00\x00" + b"\x00\x01garbage-not-tiff"
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    p = _write(tmp_path, "badexif.jpg", b"\xff\xd8" + app1 + b"\xff\xd9")
    assert _has(p) is True


def test_exif_without_gps_still_needs_pixel_check(tmp_path, no_ocr):
    """Valid EXIF/TIFF structure but no GPS IFD -> EXIF is clean, yet the
    pixels are uninspectable without OCR -> restricted."""
    # IFD0 with one ordinary tag (ImageDescription), no GPSInfo pointer.
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8)
    tiff += struct.pack("<H", 1)                       # 1 entry
    tiff += struct.pack("<HHII", 0x010E, 2, 4, 26)     # ASCII count 4
    tiff += struct.pack("<I", 0)                       # next IFD
    tiff += b"abc\x00"
    payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    p = _write(tmp_path, "plainexif.jpg", b"\xff\xd8" + app1 + b"\xff\xd9")
    assert _has(p) is True


def test_exif_without_gps_allowed_when_ocr_clean(tmp_path, clean_ocr):
    tiff = b"II" + struct.pack("<H", 42) + struct.pack("<I", 8)
    tiff += struct.pack("<H", 1)
    tiff += struct.pack("<HHII", 0x010E, 2, 4, 26)
    tiff += struct.pack("<I", 0)
    tiff += b"abc\x00"
    payload = b"Exif\x00\x00" + tiff
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    p = _write(tmp_path, "plainexif.jpg", b"\xff\xd8" + app1 + b"\xff\xd9")
    assert _has(p) is False


def test_malformed_tiff_fails_closed(tmp_path):
    p = _write(tmp_path, "bad.tif", b"II" + b"\x00" * 32)
    assert _has(p) is True


# ------------------------------------------- embedded images in docs ----

def _real_jpeg(with_gps: bool) -> bytes:
    """A decodable JPEG (PIL) with an injected APP1 EXIF segment."""
    Image = pytest.importorskip("PIL.Image")
    import io
    img = Image.new("RGB", (8, 8), (10, 200, 10))
    buf = io.BytesIO()
    img.save(buf, "JPEG")
    jpg = buf.getvalue()
    if not with_gps:
        return jpg
    payload = b"Exif\x00\x00" + _tiff_with_gps()
    app1 = b"\xff\xe1" + struct.pack(">H", len(payload) + 2) + payload
    return jpg[:2] + app1 + jpg[2:]


def _minimal_docx(path, media_name: str, media_bytes: bytes):
    ct = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
          '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
          '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
          '<Default Extension="xml" ContentType="application/xml"/>'
          '<Default Extension="jpeg" ContentType="image/jpeg"/>'
          '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
          '</Types>')
    docxml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
              '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
              '<w:body><w:p><w:r><w:t>Notes</w:t></w:r></w:p></w:body></w:document>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
            '</Relationships>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("[Content_Types].xml", ct)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", docxml)
        z.writestr(media_name, media_bytes)


def test_pdf_embedded_image_exif_gps_detected(tmp_path):
    pymupdf = pytest.importorskip("pymupdf")
    p = tmp_path / "withphoto.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "General habitat notes, no coordinates")
    page.insert_image(pymupdf.Rect(50, 50, 200, 200),
                      stream=_real_jpeg(with_gps=True))
    doc.save(str(p))
    doc.close()
    assert _has(p) is True


def test_pdf_embedded_image_without_gps_fails_closed(tmp_path, no_ocr):
    """EXIF-clean embedded photo + no OCR -> uninspectable pixels."""
    pymupdf = pytest.importorskip("pymupdf")
    p = tmp_path / "withphoto2.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(50, 50, 200, 200),
                      stream=_real_jpeg(with_gps=False))
    doc.save(str(p))
    doc.close()
    assert _has(p) is True


def test_pdf_embedded_image_allowed_when_ocr_clean(tmp_path, clean_ocr):
    pymupdf = pytest.importorskip("pymupdf")
    p = tmp_path / "withphoto3.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(50, 50, 200, 200),
                      stream=_real_jpeg(with_gps=False))
    doc.save(str(p))
    doc.close()
    assert _has(p) is False


def test_pdf_embedded_image_burned_coords_detected(tmp_path, coord_ocr):
    """A photo with coordinates printed into the pixels (no EXIF) is
    caught by OCR inside the PDF."""
    pymupdf = pytest.importorskip("pymupdf")
    p = tmp_path / "withphoto4.pdf"
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_image(pymupdf.Rect(50, 50, 200, 200),
                      stream=_real_jpeg(with_gps=False))
    doc.save(str(p))
    doc.close()
    assert _has(p) is True


def test_docx_embedded_image_exif_gps_detected(tmp_path):
    pytest.importorskip("docx")
    p = tmp_path / "withphoto.docx"
    _minimal_docx(p, "word/media/image1.jpeg", _real_jpeg(with_gps=True))
    assert _has(p) is True


def test_docx_embedded_image_fails_closed_without_ocr(tmp_path, no_ocr):
    pytest.importorskip("docx")
    p = tmp_path / "withphoto2.docx"
    _minimal_docx(p, "word/media/image1.jpeg", _real_jpeg(with_gps=False))
    assert _has(p) is True


def test_docx_embedded_image_allowed_when_ocr_clean(tmp_path, clean_ocr):
    pytest.importorskip("docx")
    p = tmp_path / "withphoto3.docx"
    _minimal_docx(p, "word/media/image1.jpeg", _real_jpeg(with_gps=False))
    assert _has(p) is False


# --------------------------------------- full-content scan coverage ----

def test_text_coordinates_after_scan_window_are_restricted(tmp_path):
    """Coordinates beyond the old 512 KB prefix window must still be
    found — the whole file (up to the inspection budget) is scanned."""
    filler = "habitat notes, no positions recorded.\n" * 20_000  # >512 KB
    p = _write(tmp_path, "late.txt",
               (filler + "surveyed at 52.1234, -1.5678\n").encode())
    assert p.stat().st_size > 512 * 1024
    assert _has(p) is True


def test_quoted_single_column_csv_coordinates_are_restricted(tmp_path):
    """A single quoted text column holding a coordinate pair must be
    detected even with no numeric neighbour columns."""
    p = _write(tmp_path, "sites.csv",
               b"notes\n"
               b"\"visited the pond\"\n"
               b"\"52.123456, -1.123456\"\n"
               b"\"left the site\"\n")
    assert _has(p) is True


def test_wkt_geometry_csv_is_restricted(tmp_path):
    p = _write(tmp_path, "geometry.csv",
               b"geometry\n"
               b"\"POINT (-1.123456 52.123456)\"\n"
               b"\"POINT (-1.223456 52.223456)\"\n")
    assert _has(p) is True


def test_csv_coordinates_after_500_rows_are_restricted(tmp_path):
    """Coordinates appearing only after the old 500-row cutoff must be
    detected — scanning is bounded by a much larger row budget."""
    lines = ["a,b"] + [f"site-{i},note" for i in range(600)]
    lines += [f"52.1234{i},-1.5678{i}" for i in range(5)]
    p = _write(tmp_path, "late.csv", ("\n".join(lines) + "\n").encode())
    assert _has(p) is True


def test_unreadable_file_fails_closed(tmp_path):
    """A file that cannot be stat'ed/read must never be declared safe."""
    missing = tmp_path / "does_not_exist.txt"
    assert _has(missing) is True
    missing_csv = tmp_path / "does_not_exist.csv"
    assert _has(missing_csv) is True


def test_oversized_kmz_kml_member_fails_closed(tmp_path):
    """A KML member larger than the inspection budget cannot be skipped —
    the archive is restricted."""
    p = tmp_path / "big.kmz"
    with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("doc.kml",
                    "<kml>" + "x" * (geo_privacy.MAX_KMZ_MEMBER_BYTES + 1)
                    + "</kml>")
    assert _has(p) is True


def test_kmz_too_many_entries_fails_closed(tmp_path):
    p = tmp_path / "many.kmz"
    with zipfile.ZipFile(p, "w") as zf:
        for i in range(geo_privacy.MAX_KMZ_ENTRIES + 1):
            zf.writestr(f"f{i}.kml", "<kml/>")
    assert _has(p) is True


def test_deeply_nested_json_coordinates_detected(tmp_path):
    inner = '{"latitude": 52.1234, "longitude": -1.5678}'
    doc = inner
    for _ in range(20):
        doc = '{"a": ' + doc + "}"
    p = _write(tmp_path, "deep.json", doc.encode())
    assert _has(p) is True


# ------------------------------------- free-text coordinate formats ----

@pytest.mark.parametrize(
    "content",
    [
        "Observed at 52.123456 -1.567890",
        "POINT (-1.567890 52.123456)",
        "latitude 52.123456 longitude -1.567890",
        "POINT Z (-1.567890 52.123456 10)",
        "Survey location: 52.123456\t-1.567890",
        "LINESTRING (-1.567890 52.123456, -1.567000 52.124000)",
        "decimal_latitude: 52.123456; decimal_longitude=-1.567890",
    ],
)
def test_text_detects_additional_coordinate_formats(
    tmp_path, content
):
    path = _write(
        tmp_path,
        "coordinates.txt",
        content.encode("utf-8"),
    )

    assert geo_privacy.file_may_contain_coordinates(
        path, ".txt"
    ) is True


def test_text_redaction_masks_whitespace_coordinate_pair():
    text = "Observed at 52.123456 -1.567890"

    result = geo_privacy.redact_text(text)

    assert "52.123456" not in result
    assert "-1.567890" not in result


def test_text_redaction_masks_labelled_coordinate_pair():
    text = "latitude 52.123456 longitude -1.567890"

    result = geo_privacy.redact_text(text)

    assert "52.123456" not in result
    assert "-1.567890" not in result


def test_text_redaction_masks_wkt_geometry():
    text = (
        "Survey geometry: "
        "POINT (-1.567890 52.123456)"
    )

    result = geo_privacy.redact_text(text)

    assert "-1.567890" not in result
    assert "52.123456" not in result


def test_text_redaction_masks_nested_wkt_geometry():
    text = (
        "POLYGON ((-1.567890 52.123456, "
        "-1.568000 52.124000, "
        "-1.567890 52.123456))"
    )

    result = geo_privacy.redact_text(text)

    assert "-1.567890" not in result
    assert "52.123456" not in result
    assert "[precise geometry redacted]" in result


def test_text_redaction_masks_multiline_wkt_geometry():
    text = (
        "Survey geometry:\n"
        "LINESTRING (\n"
        "  -1.567890 52.123456,\n"
        "  -1.567000 52.124000\n"
        ")\n"
        "End of survey."
    )

    result = geo_privacy.redact_text(text)

    assert "-1.567890" not in result
    assert "52.123456" not in result
    assert "End of survey." in result
