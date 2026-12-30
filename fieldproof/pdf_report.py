"""Professional PDF audit report generated from the shared report data.

Both the Markdown report (report.render_markdown) and this PDF render from
report.collect_report_data(), so the two formats cannot diverge. All
user-supplied text is XML-escaped before reaching ReportLab Paragraphs —
uploaded content is untrusted and never interpreted as markup.
"""
import math
from datetime import datetime, timezone
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import (Flowable, PageBreak, Paragraph, SimpleDocTemplate,
                                Spacer, Table, TableStyle)
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as pdfcanvas

from . import config, mapdata, report as report_mod, store

# ---------------------------------------------------------------- design ----

GREEN = colors.HexColor("#1B4332")       # primary headings / brand
GREEN_LT = colors.HexColor("#D8EBDD")    # light green fills
SLATE = colors.HexColor("#334155")       # secondary text
SLATE_LT = colors.HexColor("#F1F5F9")    # table alt rows
RED_DARK = colors.HexColor("#7F1D1D")
RED = colors.HexColor("#B91C1C")
AMBER = colors.HexColor("#B45309")
AMBER_LT = colors.HexColor("#FEF3C7")
BLUE = colors.HexColor("#1D4ED8")
GREY = colors.HexColor("#64748B")
LINE = colors.HexColor("#CBD5E1")

SEVERITY_COLOR = {"critical": RED_DARK, "high": RED, "medium": AMBER,
                  "low": BLUE}
VERDICT_COLOR = {"supported": colors.HexColor("#15803D"),
                 "partly_supported": AMBER,
                 "contradicted": RED_DARK, "not_supported": RED_DARK,
                 "cannot_assess": GREY}

def _rl_font_dir() -> Path:
    """Directory containing ReportLab's bundled TTF fonts (Vera family)."""
    import reportlab
    return Path(reportlab.__file__).resolve().parent / "fonts"


# (registered name, path) candidates, tried in order. DejaVu is preferred
# when the Docker image provides it; ReportLab's bundled Vera fonts are the
# always-available fallback (they ship inside the reportlab wheel, so no
# system package install is required).
_FONT_CANDIDATES = [
    ("FP Sans", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
    ("FP Sans", "/usr/share/fonts/dejavu/DejaVuSans.ttf"),
    ("FP Sans", "/Library/Fonts/DejaVuSans.ttf"),
    ("FP Sans", _rl_font_dir() / "Vera.ttf"),
]
_FONT_BOLD_CANDIDATES = [
    ("FP Sans Bold", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("FP Sans Bold", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ("FP Sans Bold", "/Library/Fonts/DejaVuSans-Bold.ttf"),
    ("FP Sans Bold", _rl_font_dir() / "VeraBd.ttf"),
]
_FONT_ITALIC_CANDIDATES = [
    ("FP Sans Italic", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf"),
    ("FP Sans Italic", "/usr/share/fonts/dejavu/DejaVuSans-Oblique.ttf"),
    ("FP Sans Italic", _rl_font_dir() / "VeraIt.ttf"),
]

_FONT = "Helvetica"
_FONT_BOLD = "Helvetica-Bold"
_FONT_ITALIC = "Helvetica-Oblique"


def _register_fonts() -> None:
    """Register a Unicode TTF when available; fall back to built-ins."""
    global _FONT, _FONT_BOLD, _FONT_ITALIC
    have = set(pdfmetrics.getRegisteredFontNames())

    def pick(candidates, fallback):
        for name, path in candidates:
            p = Path(path)
            if name in have:
                return name
            if p.exists():
                try:
                    pdfmetrics.registerFont(TTFont(name, str(p)))
                    return name
                except Exception:
                    continue
        return fallback

    _FONT = pick(_FONT_CANDIDATES, "Helvetica")
    _FONT_BOLD = pick(_FONT_BOLD_CANDIDATES, "Helvetica-Bold")
    _FONT_ITALIC = pick(_FONT_ITALIC_CANDIDATES, "Helvetica-Oblique")
    if _FONT != "Helvetica":
        try:
            pdfmetrics.registerFontFamily(
                _FONT, normal=_FONT, bold=_FONT_BOLD, italic=_FONT_ITALIC,
                boldItalic=_FONT_BOLD)
        except Exception:
            pass


def _st(name, **kw):
    base = {"fontName": _FONT, "fontSize": 9, "leading": 12,
            "textColor": SLATE}
    base.update(kw)
    return ParagraphStyle(name, **base)


_register_fonts()

ST_BODY = _st("body")
ST_SMALL = _st("small", fontSize=7.5, leading=9.5)
ST_TINY = _st("tiny", fontSize=6.5, leading=8)
ST_H1 = _st("h1", fontName=_FONT_BOLD, fontSize=20, leading=24,
            textColor=GREEN)
ST_H2 = _st("h2", fontName=_FONT_BOLD, fontSize=13, leading=16,
            textColor=GREEN, spaceBefore=10, spaceAfter=4)
ST_H3 = _st("h3", fontName=_FONT_BOLD, fontSize=10.5, leading=13,
            textColor=SLATE, spaceBefore=6, spaceAfter=2)
ST_TITLE = _st("title", fontName=_FONT_BOLD, fontSize=26, leading=30,
               textColor=GREEN, alignment=TA_CENTER)
ST_SUB = _st("sub", fontSize=12, leading=15, textColor=SLATE,
             alignment=TA_CENTER)
ST_BRAND = _st("brand", fontName=_FONT_BOLD, fontSize=15, leading=18,
               textColor=GREEN, alignment=TA_CENTER,
               spaceAfter=2)
ST_WARN = _st("warn", fontName=_FONT_BOLD, fontSize=10, leading=13,
              textColor=RED_DARK, alignment=TA_CENTER)
ST_NOTE = _st("note", fontSize=8, leading=10, textColor=GREY,
              alignment=TA_CENTER)


def esc(s) -> str:
    """Escape untrusted text for ReportLab Paragraph markup."""
    return escape("" if s is None else str(s))


def _p(text, style=ST_BODY) -> Paragraph:
    return Paragraph(esc(text), style)


def _ph(text, style=ST_BODY) -> Paragraph:
    """Paragraph from already-safe markup (internal labels only)."""
    return Paragraph(text, style)


def _table(rows, widths, header=True, font_size=7.5):
    """Simple styled table; first row is a header when `header`."""
    styles = {}

    def cell_style(bold=False, white=False):
        key = (bold, white)
        if key not in styles:
            styles[key] = _st(f"c{len(styles)}", fontSize=font_size,
                              leading=font_size + 2,
                              fontName=_FONT_BOLD if bold else _FONT,
                              textColor=colors.white if white else SLATE)
        return styles[key]

    data = []
    for r_i, r in enumerate(rows):
        is_head = header and r_i == 0
        data.append([Paragraph(esc(str(c)),
                               cell_style(bold=is_head, white=is_head))
                     for c in r])
    t = Table(data, colWidths=widths, repeatRows=1 if header else 0,
              hAlign="LEFT")
    style = [
        ("GRID", (0, 0), (-1, -1), 0.4, LINE),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if header:
        style.append(("BACKGROUND", (0, 0), (-1, 0), GREEN))
    for r in range(1 if header else 0, len(rows)):
        if r % 2 == 0:
            style.append(("BACKGROUND", (0, r), (-1, r), SLATE_LT))
    t.setStyle(TableStyle(style))
    return t


def _kv_table(pairs, widths=(60 * mm, 96 * mm)):
    return _table([[k, v] for k, v in pairs], widths)


def _status_info(data: dict) -> dict:
    approval = data["approval"]
    decision = approval.get("decision", "pending")
    if decision == "approve":
        label = "Approved by reviewer"
        color = colors.HexColor("#15803D")
        watermark = None
    elif decision == "reject":
        label = "REJECTED — NOT FOR ISSUE"
        color = RED_DARK
        watermark = "REJECTED — NOT FOR ISSUE"
    else:
        label = "DRAFT — AWAITING HUMAN REVIEW"
        color = AMBER
        watermark = "DRAFT — AWAITING HUMAN REVIEW"
    if data["incomplete"]:
        label += "  ·  INCOMPLETE AUDIT"
        watermark = watermark or "INCOMPLETE AUDIT"
        color = RED_DARK if decision == "approve" else color
    if data["offline"]:
        label += "  ·  OFFLINE MODE"
        watermark = watermark or "OFFLINE — SCRIPTED OUTPUT"
    return {"decision": decision, "label": label, "color": color,
            "watermark": watermark}


def _banner(data: dict, info: dict) -> list:
    """Prominent status callouts rendered near the top of the report body."""
    out = []
    if info["decision"] != "approve":
        out.append(_ph(
            f'<font color="{info["color"].hexval()}">'
            f'<b>{esc(info["label"])}</b></font>', ST_WARN))
    if data["incomplete"]:
        out.append(_p("INCOMPLETE AUDIT — these stages did not finish cleanly: "
                      + ", ".join(data["incomplete"])
                      + ". Do not treat this report as a pass.", ST_WARN))
    if data["offline"]:
        out.append(_p("OFFLINE MODE — agent text and verdicts are scripted "
                      "placeholders, not AI judgement.", ST_WARN))
    return out


# ------------------------------------------------------------- canvas -------

class _AuditCanvas(pdfcanvas.Canvas):
    """Adds running header, confidentiality footer and status watermark.

    Page 1 is the cover: it gets the footer but no running header.
    """

    def __init__(self, filename, *args, header=None, watermark=None, **kwargs):
        super().__init__(filename, *args, **kwargs)
        self._fp_header = header or {}
        self._fp_watermark = watermark
        self._fp_saved = []

    def showPage(self):
        self._fp_saved.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._fp_saved)
        for state in self._fp_saved:
            self.__dict__.update(state)
            self._draw_furniture(total)
            pdfcanvas.Canvas.showPage(self)
        pdfcanvas.Canvas.save(self)

    def _draw_furniture(self, total):
        w, h = A4
        page = self._pageNumber
        if page > 1:
            self.setFont(_FONT_BOLD, 7.5)
            self.setFillColor(GREEN)
            self.drawString(42, h - 30, "FIELDPROOF  |  ECOLOGICAL EVIDENCE AUDIT")
            self.setFont(_FONT, 7.5)
            self.setFillColor(SLATE)
            ref = self._fp_header.get("run_id", "")
            proj = self._fp_header.get("project", "")
            right = f"Audit ref: {ref}"
            if proj:
                right += f"   ·   {proj}"
            self.drawRightString(w - 42, h - 30, right)
            self.setStrokeColor(LINE)
            self.setLineWidth(0.5)
            self.line(42, h - 35, w - 42, h - 35)
        # footer on every page
        self.setFont(_FONT, 7)
        self.setFillColor(GREY)
        self.drawCentredString(w / 2, 30,
                               "Evidence audit — not regulatory certification")
        self.drawRightString(w - 42, 30, f"Page {page} of {total}")
        # status watermark (draft / rejected / incomplete / offline)
        if self._fp_watermark:
            self.saveState()
            self.setFont(_FONT_BOLD, 52)
            self.setFillColor(colors.Color(0.55, 0.55, 0.55, alpha=0.10))
            self.translate(w / 2, h / 2)
            self.rotate(38)
            self.drawCentredString(0, 0, self._fp_watermark)
            self.restoreState()


# ------------------------------------------------------------ geo map --------

def _iter_positions(geom):
    """Yield coordinate lists ([lon, lat, ...]) from any GeoJSON geometry."""
    if not isinstance(geom, dict):
        return
    t, c = geom.get("type"), geom.get("coordinates")
    if t == "Point":
        yield c
    elif t in ("MultiPoint", "LineString"):
        for p in c or []:
            yield p
    elif t in ("MultiLineString", "Polygon"):
        for part in c or []:
            for p in part or []:
                yield p
    elif t == "MultiPolygon":
        for poly in c or []:
            for ring in poly or []:
                for p in ring or []:
                    yield p


def _features(fc):
    if isinstance(fc, dict):
        for f in fc.get("features") or []:
            if isinstance(f, dict):
                yield f


def _projector(lon, lat):
    """Return f(lon, lat) -> (x_m, y_m) in a local projected CRS.

    Uses UTM via pyproj when available; falls back to a local equirectangular
    approximation so the map still renders. Never mixes EPSG:4326 degrees
    with metre-scale drawing coordinates.
    """
    try:
        from pyproj import Transformer
        zone = int((lon + 180) / 6) + 1
        epsg = (32600 if lat >= 0 else 32700) + zone
        t = Transformer.from_crs("EPSG:4326", f"EPSG:{epsg}", always_xy=True)
        return lambda lo, la: t.transform(lo, la), f"UTM zone {zone}{'N' if lat >= 0 else 'S'}"
    except Exception:
        kx = 111320.0 * math.cos(math.radians(lat))
        ky = 110540.0
        return lambda lo, la: ((lo - lon) * kx, (la - lat) * ky), \
            "local equirectangular approximation"


class _MapFlowable(Flowable):
    """Self-contained vector map drawn with the ReportLab canvas.

    Renders boundary, habitats, planned route, recorded tracks and coverage
    discrepancies from the run snapshot. Observation markers are drawn only
    when precise locations were explicitly requested.
    """

    def __init__(self, payload, include_observations=False,
                 width=357, height=190):
        super().__init__()
        self.payload = payload or {}
        self.include_observations = include_observations
        self.width = width
        self.height = height

    def wrap(self, aw, ah):
        return (self.width, self.height)

    def draw(self):
        c = self.canv
        layers = (self.payload.get("layers") or {})
        feats = {name: list(_features(layers.get(name)))
                 for name in ("boundary", "habitats", "planned_route",
                              "survey_tracks", "coverage_gaps", "observations")}
        if not any(feats.values()):
            c.setFont(_FONT, 9)
            c.setFillColor(GREY)
            c.drawCentredString(self.width / 2, self.height / 2,
                                "No geographic layers in this run's snapshot.")
            return

        # collect a representative lon/lat for the projection choice
        all_pos = []
        for name in ("boundary", "habitats", "planned_route",
                     "survey_tracks", "coverage_gaps"):
            for f in feats[name]:
                all_pos += list(_iter_positions(f.get("geometry")))
        if self.include_observations:
            for f in feats["observations"]:
                all_pos += list(_iter_positions(f.get("geometry")))
        valid = [p for p in all_pos
                 if isinstance(p, (list, tuple)) and len(p) >= 2
                 and all(isinstance(v, (int, float)) for v in p[:2])]
        if not valid:
            c.setFont(_FONT, 9)
            c.setFillColor(GREY)
            c.drawCentredString(self.width / 2, self.height / 2,
                                "Geographic layers contain no valid coordinates.")
            return
        clon = sum(float(p[0]) for p in valid) / len(valid)
        clat = sum(float(p[1]) for p in valid) / len(valid)
        project, crs_label = _projector(clon, clat)

        # project everything and compute bounds
        drawn = []  # (kind, geom) already filtered
        xs, ys = [], []

        def proj_geom(geom):
            """Return projected structure mirroring the geometry."""
            if not isinstance(geom, dict):
                return None
            t = geom.get("type")
            if t == "Point":
                co = geom.get("coordinates")
                if isinstance(co, (list, tuple)) and len(co) >= 2:
                    x, y = project(float(co[0]), float(co[1]))
                    xs.append(x); ys.append(y)
                    return ("point", x, y)
            elif t in ("MultiPoint", "LineString"):
                pts = []
                for p in geom.get("coordinates") or []:
                    if isinstance(p, (list, tuple)) and len(p) >= 2:
                        x, y = project(float(p[0]), float(p[1]))
                        pts.append((x, y)); xs.append(x); ys.append(y)
                if t == "LineString" and pts:
                    return ("line", pts)
                return ("points", pts)
            elif t in ("MultiLineString", "Polygon"):
                parts = []
                for part in geom.get("coordinates") or []:
                    pts = []
                    for p in part or []:
                        if isinstance(p, (list, tuple)) and len(p) >= 2:
                            x, y = project(float(p[0]), float(p[1]))
                            pts.append((x, y)); xs.append(x); ys.append(y)
                    if pts:
                        parts.append(pts)
                if t == "Polygon":
                    return ("poly", parts)
                return ("lines", parts)
            elif t == "MultiPolygon":
                polys = []
                for poly in geom.get("coordinates") or []:
                    rings = []
                    for ring in poly or []:
                        pts = []
                        for p in ring or []:
                            if isinstance(p, (list, tuple)) and len(p) >= 2:
                                x, y = project(float(p[0]), float(p[1]))
                                pts.append((x, y)); xs.append(x); ys.append(y)
                        if pts:
                            rings.append(pts)
                    if rings:
                        polys.append(rings)
                return ("multipoly", polys)
            return None

        for name in ("habitats", "boundary", "coverage_gaps",
                     "planned_route", "survey_tracks", "observations"):
            if name == "observations" and not self.include_observations:
                continue
            for f in feats[name]:
                pg = proj_geom(f.get("geometry"))
                if pg:
                    drawn.append((name, pg))

        if not xs:
            c.setFont(_FONT, 9)
            c.setFillColor(GREY)
            c.drawCentredString(self.width / 2, self.height / 2,
                                "Geographic layers contain no valid coordinates.")
            return

        pad = 26
        x0, x1 = min(xs), max(xs)
        y0, y1 = min(ys), max(ys)
        dx = max(x1 - x0, 1.0)
        dy = max(y1 - y0, 1.0)
        scale = min((self.width - 2 * pad) / dx,
                    (self.height - 2 * pad - 14) / dy)
        # reserve legend strip at the bottom
        ox = pad + (self.width - 2 * pad - dx * scale) / 2 - x0 * scale
        oy = pad + 14 + (self.height - 2 * pad - 14 - dy * scale) / 2 - y0 * scale

        def X(x):
            return ox + x * scale

        def Y(y):
            return oy + y * scale

        def make_path(rings, close=True):
            """Build a PDF path object from rings of projected (x, y) metres."""
            path = c.beginPath()
            n = 0
            for ring in rings:
                if len(ring) < (3 if close else 2):
                    continue
                path.moveTo(X(ring[0][0]), Y(ring[0][1]))
                for x, y in ring[1:]:
                    path.lineTo(X(x), Y(y))
                if close:
                    path.close()
                n += 1
            return path if n else None

        def paint(path, fill=None, stroke=None, width=0.8, dash=None):
            if path is None:
                return
            c.saveState()
            if fill is not None:
                c.setFillColor(fill)
            if stroke is not None:
                c.setStrokeColor(stroke)
                c.setLineWidth(width)
            if dash:
                c.setDash(list(dash))
            c.drawPath(path, stroke=1 if stroke is not None else 0,
                       fill=1 if fill is not None else 0)
            c.restoreState()

        # ---- draw layers, back to front --------------------------------
        for name, pg in drawn:
            kind = pg[0]
            if name == "habitats":
                if kind == "poly":
                    paint(make_path(pg[1]), fill=GREEN_LT)
                elif kind == "multipoly":
                    for poly in pg[1]:
                        paint(make_path(poly), fill=GREEN_LT)
            elif name == "boundary":
                fill_col = colors.Color(0.85, 0.95, 0.88)
                if kind == "poly":
                    paint(make_path(pg[1]), fill=fill_col, stroke=GREEN,
                          width=1.4)
                elif kind == "multipoly":
                    for poly in pg[1]:
                        paint(make_path(poly), fill=fill_col, stroke=GREEN,
                              width=1.4)
            elif name == "coverage_gaps":
                if kind == "poly":
                    paint(make_path(pg[1]),
                          fill=colors.Color(1, 0.9, 0.85), stroke=RED,
                          width=0.9, dash=[3, 2])
                elif kind == "multipoly":
                    for poly in pg[1]:
                        paint(make_path(poly),
                              fill=colors.Color(1, 0.9, 0.85), stroke=RED,
                              width=0.9, dash=[3, 2])
                elif kind in ("line", "lines"):
                    rings = ([pg[1]] if kind == "line" else pg[1])
                    for pts in rings:
                        paint(make_path([pts], close=False), stroke=RED,
                              width=1.0, dash=[3, 2])
            elif name == "planned_route":
                rings = ([pg[1]] if kind == "line" else
                         pg[1] if kind == "lines" else [])
                for pts in rings:
                    paint(make_path([pts], close=False), stroke=GREY,
                          width=1.0, dash=[4, 3])
            elif name == "survey_tracks":
                rings = ([pg[1]] if kind == "line" else
                         pg[1] if kind == "lines" else [])
                for pts in rings:
                    paint(make_path([pts], close=False), stroke=BLUE,
                          width=1.4)
            elif name == "observations":
                if kind == "point":
                    c.setFillColor(RED_DARK)
                    c.circle(X(pg[1]), Y(pg[2]), 2.4, fill=1, stroke=0)
                elif kind == "points":
                    for x, y in pg[1]:
                        c.setFillColor(RED_DARK)
                        c.circle(X(x), Y(y), 2.4, fill=1, stroke=0)

        # frame
        c.setStrokeColor(LINE)
        c.setLineWidth(0.6)
        c.rect(pad - 8, 8, self.width - 2 * pad + 16, self.height - 16)

        # ---- legend ----------------------------------------------------
        lx, ly = pad - 4, 12
        c.setFont(_FONT, 6.5)
        c.setFillColor(SLATE)
        items = [(GREEN_LT, GREEN, "Site boundary"),
                 (GREEN_LT, GREEN, "Habitat"),
                 (None, GREY, "Planned route"),
                 (None, BLUE, "Recorded track"),
                 (colors.Color(1, 0.9, 0.85), RED, "Coverage gap")]
        if self.include_observations:
            items.append((RED_DARK, RED_DARK, "Observation"))
        for i, (fill, stroke, label) in enumerate(items):
            yy = ly + i * 9
            if fill is not None:
                c.setFillColor(fill)
                c.rect(lx, yy - 2, 12, 6, fill=1, stroke=0)
                c.setStrokeColor(stroke)
                c.rect(lx, yy - 2, 12, 6, fill=0, stroke=1)
            else:
                c.setStrokeColor(stroke)
                c.setDash([4, 3] if stroke == GREY else [])
                c.line(lx, yy + 1, lx + 12, yy + 1)
                c.setDash([])
            c.setFillColor(SLATE)
            c.drawString(lx + 15, yy, label)
        c.setDash([])

        # ---- north arrow -------------------------------------------------
        nx, ny = self.width - pad + 4, self.height - 26
        c.setStrokeColor(SLATE)
        c.setLineWidth(1.0)
        c.line(nx, ny, nx, ny + 14)
        c.line(nx, ny + 14, nx - 3, ny + 9)
        c.line(nx, ny + 14, nx + 3, ny + 9)
        c.setFont(_FONT_BOLD, 8)
        c.setFillColor(SLATE)
        c.drawCentredString(nx, ny + 17, "N")

        # ---- scale bar ---------------------------------------------------
        target_m = 100.0
        bar_px = target_m * scale
        while bar_px > 110 and target_m > 1:
            target_m /= 2
            bar_px = target_m * scale
        while bar_px < 25 and target_m < 10000:
            target_m *= 2
            bar_px = target_m * scale
        sx = self.width - pad + 4 - bar_px
        sy = 14
        c.setStrokeColor(SLATE)
        c.setLineWidth(0.8)
        c.line(sx, sy, sx + bar_px, sy)
        c.line(sx, sy - 2, sx, sy + 2)
        c.line(sx + bar_px, sy - 2, sx + bar_px, sy + 2)
        c.setFont(_FONT, 6.5)
        c.drawCentredString(sx + bar_px / 2, sy - 8,
                            f"{target_m:g} m" if target_m < 1000
                            else f"{target_m / 1000:g} km")

        # ---- CRS + disclosure caption ------------------------------------
        c.setFont(_FONT, 6.5)
        c.setFillColor(GREY)
        c.drawString(pad - 4, 4,
                     f"Projection: {crs_label} (metres); source coordinates "
                     f"EPSG:4326. CRS: {self.payload.get('crs', 'EPSG:4326')}.")
        note = ("Precise observation locations included in this export."
                if self.include_observations else
                "Precise observation locations excluded from this export "
                "(coordinate disclosure: off).")
        c.drawRightString(self.width - pad + 4, 4, note)


def _section(num, title, inner):
    return [Paragraph(f"{num}. {esc(title)}", ST_H2)] + inner


# ------------------------------------------------------------ sections ------

def _report_reference(run_id: str, generated: str) -> str:
    """Unique, deterministic report reference for this issuance."""
    import hashlib
    digest = hashlib.sha256(f"{run_id}|{generated}".encode()).hexdigest()
    return f"FP-{run_id[:8].upper()}-{digest[:6].upper()}"


def _approver_credentials(approval: dict) -> str:
    """Credential verification status of the approving user, if known."""
    actor_id = approval.get("actor_id") or ""
    if not actor_id or actor_id in ("service", "anonymous"):
        return "not an individual account"
    try:
        from .auth import users as auth_users
        user = auth_users.get_user(actor_id)
        if not user:
            return "unknown"
        status = user.get("credentials_status", "unverified")
        return {"verified": "verified",
                "submitted": "submitted — pending verification",
                "rejected": "rejected",
                "expired": "expired"}.get(status, status)
    except Exception:
        return "unknown"


def _cover(data, info):
    project = data["project"]
    generated = datetime.now(timezone.utc).isoformat(timespec="seconds")
    project_name = project.get("name") or data["run_id"]
    report_ref = _report_reference(data["run_id"], generated)
    # Previous approved audit of the same project, for re-audit context.
    prev_ref = ""
    try:
        folder = (store.get(data["run_id"], "meta", "project") or {}
                  ).get("folder") or ""
        prev = store.previous_run(folder, data["run_id"]) if folder else None
        prev_ref = prev or ""
    except Exception:
        prev_ref = ""
    rows = [
        ["Report reference", report_ref],
        ["Location", f"{project.get('lat', '?')}, {project.get('lon', '?')} "
                     f"({config.JURISDICTION})"],
        ["Assessment date", str(project.get("as_of") or "today")],
        ["Survey type", _survey_label(data)],
        ["Required seasons",
         ", ".join(project.get("required_seasons") or ["not declared"])],
        ["Audit reference", data["run_id"]],
        ["Previous approved audit", prev_ref or "none"],
        ["Report generated", generated + " UTC"],
        ["Execution mode",
         "offline — scripted placeholders" if data["offline"] else "live"],
        ["Backend", f"{data['backend'].get('version', 'unknown')} "
                    f"({data['backend'].get('build_sha', 'unknown')})"],
    ]
    status_table = Table(
        [[Paragraph(f'<b>{esc(info["label"])}</b>',
                    _st("st", fontName=_FONT_BOLD, fontSize=11, leading=14,
                        textColor=info["color"], alignment=TA_CENTER))]],
        colWidths=[150 * mm], rowHeights=[11 * mm], hAlign="CENTER")
    status_table.setStyle(TableStyle([
        ("BOX", (0, 0), (-1, -1), 1.2, info["color"]),
        ("BACKGROUND", (0, 0), (-1, -1),
         colors.Color(0.96, 0.97, 0.96)),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return [
        Spacer(1, 30 * mm),
        Paragraph("FIELDPROOF", ST_BRAND),
        Paragraph("Ecological Evidence Audit", ST_TITLE),
        Spacer(1, 6 * mm),
        Paragraph(esc(project_name), ST_SUB),
        Paragraph(esc(_survey_label(data, title=True)), ST_SUB),
        Spacer(1, 10 * mm),
        status_table,
        Spacer(1, 8 * mm),
        _kv_table(rows),
        Spacer(1, 8 * mm),
        Paragraph("Evidence audit, not regulatory certification or "
                  "ecological sign-off.", ST_NOTE),
        PageBreak(),
    ]


def _survey_label(data, title=False) -> str:
    if data["module"]["experimental"]:
        return f"{data['module']['name']} (PROTOTYPE, not validated)"
    return ("Night-time Bat Walkover (NBW)" if title
            else "Night-time bat walkover (NBW)")


def _exec_summary(data):
    findings = data["findings"]
    verdicts = data["verdicts"]
    claims = data["claims"]
    sev = {}
    for f in findings:
        sev[f.get("severity", "?")] = sev.get(f.get("severity", "?"), 0) + 1
    vcounts = {}
    for v in verdicts.values():
        vcounts[v.get("verdict", "?")] = vcounts.get(v.get("verdict", "?"), 0) + 1
    disputed = sum(1 for v in verdicts.values() if v.get("disputed"))
    actions = data["actions"]
    out = [_p(
        "The submitted evidence was assessed using deterministic checks and "
        "AI-assisted claim review" +
        (" (offline scripted mode — not live AI judgement)"
         if data["offline"] else "") + ".", ST_BODY)]
    rows = [["Claims extracted", str(len(claims))],
            ["Claims assessed", str(len(verdicts))]]
    for k in ("supported", "partly_supported", "contradicted", "not_supported",
              "cannot_assess"):
        if vcounts.get(k):
            rows.append([f"Verdict: {k.replace('_', ' ')}", str(vcounts[k])])
    rows.append(["Disputed verdicts", str(disputed)])
    rows.append(["Findings", str(len(findings))])
    for k in ("critical", "high", "medium", "low"):
        if sev.get(k):
            rows.append([f"Severity: {k}", str(sev[k])])
    rows.append(["Remediation actions", str(len(actions))])
    rows.append(["Adversarial challenges", str(len(data["challenges"]))])
    out.append(_table(rows, [55 * mm, 30 * mm], header=False))
    principal = [f for f in findings
                 if f.get("severity") in ("critical", "high")][:6]
    if principal:
        out.append(_p("Principal issues identified:", ST_H3))
        for f in principal:
            out.append(_p(f"• {f.get('message', '')}", ST_BODY))
    out.append(_p(f"Overall status: {data['status_text']}"
                  + (f" — {len(data['incomplete'])} stage(s) incomplete"
                     if data["incomplete"] else "")
                  + (". An approved audit may still contain unresolved "
                     "findings." if data["approval"].get("decision") == "approve"
                     else "."), ST_BODY))
    return out


def _project_info(data):
    project = data["project"]
    rows = [["Folder", project.get("folder", "")],
            ["Location", f"{project.get('lat', '?')}, {project.get('lon', '?')}"],
            ["Jurisdiction", config.JURISDICTION],
            ["Survey type", _survey_label(data)],
            ["Timezone", project.get("timezone", config.TIMEZONE)],
            ["Assessment date", str(project.get("as_of") or "today")],
            ["Required seasons",
             ", ".join(project.get("required_seasons") or ["not declared"])],
            ["Data classification",
             str(project.get("data_classification", "unspecified"))]]
    out = [_kv_table(rows)]
    warns = project.get("ingest_warnings") or []
    if warns:
        out.append(_p("Ingestion warnings:", ST_H3))
        for w in warns:
            out.append(_p(f"• {w}", ST_BODY))
    return out


def _scope(data):
    return [_p("FieldProof performs an evidence audit of submitted "
               "documentation: it checks completeness, internal consistency, "
               "geographic coverage and whether report claims are supported "
               "by the submitted records."),
            _p("FieldProof does NOT assess ecological adequacy, issue "
               "regulatory certifications, verify field identifications, or "
               "replace the judgement of a licensed ecologist. Absence of "
               "records is not evidence of absence; non-detections apply only "
               "to the surveyed periods and routes described.", ST_BODY)]


def _rulebook(data):
    rb = data["rulebook"]
    g = rb.get("meta", {})
    guidance = g.get("guidance", {})
    verification = data.get("rulebook_verification") or {}
    status = str(verification.get("status") or "unverified")
    out = [_kv_table([
        ["Guidance", f"{guidance.get('organization', '')}: "
                     f"\"{guidance.get('document', '')}\", edition "
                     f"{guidance.get('edition', '')}, amended "
                     f"{guidance.get('amendment_date', '')}"],
        ["Rulebook", f"{g.get('name', 'rules.yaml')}"],
        ["Professional verification status", status],
        ["Reviewer", str(verification.get("reviewer_name") or "—")],
        ["Professional registration",
         str(verification.get("professional_registration") or "—")],
        ["Sign-off date", str(verification.get("verified_at") or "—")],
        ["Review decision",
         str(verification.get("review_decision") or "—")],
        ["Rulebook SHA-256",
         str(verification.get("rulebook_sha256") or "not recorded")],
        ["Verified by (rulebook meta)",
         str(g.get("verified_by") or
             "none — internal heuristics are labelled per rule")],
    ])]
    if not verification.get("verified"):
        out.append(_p("METHODOLOGY NOT PROFESSIONALLY VERIFIED. This "
                      "report is an evidence audit and must not be "
                      "represented as a professionally validated "
                      "assessment.", ST_WARN))
        for problem in verification.get("problems") or []:
            out.append(_p(f"• {problem}", ST_SMALL))
        out.append(_p("This rulebook has not completed professional "
                      "ecologist verification; treat thresholds labelled "
                      "'FieldProof' as internal heuristics, not official "
                      "guidance values.", ST_WARN))
    out.append(_p("Rules sourced to 'FieldProof' are internal numerical "
                  "heuristics, not official guidance thresholds.", ST_SMALL))
    return out


def _evidence_inventory(data):
    project = data["project"]
    files = project.get("files") or {}
    manifest = data["evidence_manifest"]
    rows = []
    for name, info in sorted(files.items()):
        rows.append([name, str(info.get("sha256", "")),
                     str(info.get("bytes", 0))])
    out = []
    if rows:
        out.append(_table(rows, [62 * mm, 62 * mm, 22 * mm],
                          font_size=6.5))
    else:
        out.append(_p("No input files recorded.", ST_BODY))
    sha = (manifest.get("manifest_sha256")
           or project.get("evidence_manifest_sha256"))
    if sha:
        out.append(_kv_table([
            ["Evidence manifest SHA-256", sha],
            ["Manifest algorithm", str(manifest.get("algorithm", "sha256"))],
            ["Manifest recorded at",
             str(manifest.get("recorded_at", "—"))],
        ]))
    for w in project.get("ingest_warnings") or []:
        out.append(_p(f"• {w}", ST_BODY))
    return out


def _execution_status(data):
    statuses = data["statuses"]
    out = []
    rows = []
    for k in ("ingestion", "intake", "claim_audit", "adversarial_review",
              "remediation", "approval"):
        if k in statuses:
            rows.append([k, statuses[k]])
    for k, v in sorted(statuses.items()):
        if "_check" in k or "_explanation" in k:
            rows.append([k, v])
    if rows:
        out.append(_table(rows, [70 * mm, 40 * mm], font_size=7.5))
    reliability_data = data.get("reliability") or {}
    if reliability_data:
        circuit = reliability_data.get("provider_circuit") or {}
        out.append(_p(
            "Execution reliability: "
            f"{reliability_data.get('execution_status', 'unknown')}; "
            f"provider circuit: {circuit.get('state', 'unknown')}; "
            f"agent failures: {reliability_data.get('agent_failure_count', 0)}; "
            f"agents skipped: {reliability_data.get('agent_skipped_count', 0)}; "
            f"tool failures: {reliability_data.get('tool_failure_count', 0)}; "
            f"stage failures: {reliability_data.get('stage_failure_count', 0)}; "
            f"retries: {reliability_data.get('agent_retry_count', 0)}; "
            f"incomplete stages: {reliability_data.get('incomplete_stage_count', 0)}.",
            ST_BODY))
        if reliability_data.get("degraded"):
            out.append(_p(
                "SAFE DEGRADATION: this execution is partial. Missing AI "
                "assessments must not be treated as passed or supported.",
                ST_WARN))
    errs = data["agent_errors"]
    if errs:
        out.append(_p("Agent execution failures:", ST_H3))
        erows = [[name, str(e.get("error", "?")),
                  str(e.get("attempts", "?"))]
                 for name, e in sorted(errs.items())]
        out.append(_table(erows, [40 * mm, 80 * mm, 20 * mm], font_size=7))
    return out


def _surveys(data):
    surveys = data["surveys"]
    if not surveys:
        return [_p("No survey events on record.", ST_BODY)]
    if data["module"]["experimental"]:
        rows = [[s.get("id", "?"), str(s.get("survey_date", "?")),
                 str(s.get("surveyor") or "—"), str(s.get("method") or "—")]
                for s in surveys.values()]
        return [_table([["Visit", "Date", "Surveyor", "Method"]] + rows,
                       [30 * mm, 30 * mm, 50 * mm, 60 * mm], font_size=7)]
    rows = [[s.get("id", "?"), str(s.get("survey_date", "?")),
             str(s.get("timezone", config.TIMEZONE)),
             str(s.get("arrival_time") or "—"),
             str(s.get("stationary_observation_start") or "—"),
             f"{s.get('walk_start') or '—'}–{s.get('walk_end') or '—'}",
             str(s.get("surveyor") or "—")]
            for s in surveys.values()]
    return [_table(rows, [16 * mm, 20 * mm, 26 * mm, 18 * mm, 24 * mm,
                          30 * mm, 36 * mm], font_size=6.5)]


def _map_section(data, payload, include_precise):
    out = [_p("Spatial overview generated from this run's stored snapshot "
              "(EPSG:4326 source, projected to local metres for display). "
              + ("Precise observation locations are INCLUDED in this export "
                 "because they were explicitly requested."
                 if include_precise else
                 "Precise observation coordinates and species observation "
                 "markers are excluded by default; site geography, habitats, "
                 "routes and coverage discrepancies are still shown."),
             ST_SMALL)]
    out.append(_MapFlowable(payload, include_observations=include_precise))
    warns = payload.get("warnings") or []
    if warns:
        out.append(_p("Map notes:", ST_H3))
        for w in warns[:12]:
            out.append(_p(f"• {esc(w)}", ST_SMALL))
    return out


def _claims(data):
    claims, verdicts = data["claims"], data["verdicts"]
    if not claims:
        out = [_p("No claims were extracted — this audit is INCOMPLETE, "
                  "not a pass.", ST_WARN)]
        notes = data["project"].get("report_notes") or {}
        rejected = notes.get("claims_rejected") or []
        if rejected:
            out.append(_p(f"Intake proposed "
                          f"{notes.get('claims_proposed', len(rejected))} "
                          "claim(s); every quote failed verbatim validation "
                          "against the cited source text.", ST_BODY))
            for r in rejected[:5]:
                out.append(_p(f"• “{(r.get('quote') or '')[:120]}”", ST_SMALL))
        return out
    out = []
    for cid, c in claims.items():
        v = verdicts.get(cid, {"verdict": "cannot_assess",
                               "reasoning": "Not audited"})
        verdict = str(v.get("verdict", "cannot_assess"))
        vcolor = VERDICT_COLOR.get(verdict, GREY)
        loc = c.get("source_locator") or (
            f"page {c.get('page')}" if c.get("page") else "unknown location")
        flags = ""
        if v.get("disputed"):
            flags += "  ·  DISPUTED"
        if v.get("human_review_required"):
            flags += "  ·  HUMAN REVIEW REQUIRED"
        head = (f'<font color="{vcolor.hexval()}"><b>{esc(cid)}</b></font>'
                f'  {esc(loc)} — '
                f'<font color="{vcolor.hexval()}"><b>'
                f'{esc(verdict.replace("_", " "))}</b></font>{esc(flags)}')
        out.append(Paragraph(head, ST_H3))
        out.append(_ph(f'<i>“{esc(c.get("quote", ""))}”</i>', ST_BODY))
        if v.get("reasoning"):
            out.append(_p(v["reasoning"], ST_BODY))
        for key in ("evidence_for", "evidence_against", "missing"):
            ids = v.get(key) or []
            if ids:
                out.append(_p(f"{key.replace('_', ' ')}: "
                              + ", ".join(str(i) for i in ids), ST_SMALL))
        if v.get("safer_wording"):
            out.append(_p(f"supportable wording: {v['safer_wording']}",
                          ST_SMALL))
        out.append(Spacer(1, 3 * mm))
    return out


def _findings(data):
    findings = data["findings"]
    out = []
    sev = {}
    for f in findings:
        sev[f.get("severity", "?")] = sev.get(f.get("severity", "?"), 0) + 1
    if sev:
        out.append(_table([[k, str(v)] for k, v in sorted(sev.items())],
                          [60 * mm, 30 * mm], header=False))
        out.append(Spacer(1, 3 * mm))
    if not findings:
        out.append(_p("None.", ST_BODY))
        return out
    for f in findings:
        severity = str(f.get("severity", "?"))
        color = SEVERITY_COLOR.get(severity.lower(), SLATE)
        head = (f'<font color="{color.hexval()}"><b>{esc(f.get("id", "?"))}'
                f'</b></font>  [{esc(f.get("status", ""))}]  '
                f'<font color="{color.hexval()}"><b>'
                f'{esc(severity)}</b></font> — {esc(f.get("message", ""))}')
        out.append(Paragraph(head, ST_BODY))
        out.append(_p(f"rule: {f.get('rule', '')} · node: {f.get('node', '')} "
                      f"· subject: {f.get('subject', '')}", ST_TINY))
        for ev in f.get("evidence") or []:
            out.append(_p(f"evidence: {report_mod._describe(data['run_id'], ev)}",
                          ST_TINY))
        out.append(Spacer(1, 1.5 * mm))
    return out


def _challenges(data):
    challenges = data["challenges"]
    if not challenges:
        return [_p("None.", ST_BODY)]
    rows = [[str(ch.get("claim_id", "?")), str(ch.get("round", "?")),
             str(ch.get("challenge_reason") or "challenge"),
             str(ch.get("question", "")),
             ", ".join(str(i) for i in ch.get("evidence_ids") or [])]
            for ch in challenges.values()]
    return [_table(rows, [18 * mm, 12 * mm, 30 * mm, 70 * mm, 26 * mm],
                   font_size=6.5)]


def _remediation(data):
    actions = data["actions"]
    if not actions:
        return [_p("None.", ST_BODY)]
    rows = [[str(a.get("priority", "?")), str(a.get("type", "?")),
             str(a.get("description", "")),
             str(a.get("closing_test") or "—"),
             str(a.get("status") or "proposed"),
             str(a.get("finding_id", ""))]
            for a in actions.values()]
    out = [_table(rows, [14 * mm, 26 * mm, 60 * mm, 34 * mm, 18 * mm, 14 * mm],
                  font_size=6.5)]
    counts = {}
    for a in actions.values():
        t = a.get("type", "?")
        counts[t] = counts.get(t, 0) + 1
    out.append(_p("What is needed to close these findings:", ST_H3))
    for t, n in sorted(counts.items()):
        out.append(_p(f"• {t}: {n} action(s)", ST_BODY))
    return out


def _human_review(data):
    approval = data["approval"]
    out = []
    if approval.get("reviewer") or approval.get("decision") != "pending":
        out.append(_kv_table([
            ["Decision", str(approval.get("decision", "pending"))],
            ["Reviewer", str(approval.get("reviewer") or "—")],
            ["Approver role",
             str(approval.get("actor_role")
                 or approval.get("declared_role") or "—")],
            ["Credential verification",
             _approver_credentials(approval)],
            ["Timestamp", str(approval.get("timestamp") or "—")],
            ["Evidence-review acknowledgement",
             "yes" if approval.get("evidence_review_acknowledged") else "no"],
        ]))
        if approval.get("comment"):
            out.append(_p(f"Comment: {approval['comment']}", ST_BODY))
    else:
        out.append(_p("Pending — this is a draft, not an approved audit.",
                      ST_WARN))
    latest = data["latest_reviews"]
    events = data["review_events"]
    requests = data["evidence_requests"]
    if latest:
        out.append(_p("Latest reviewer decision per finding "
                      "(identity from authenticated sessions where "
                      "available; credential status shown per approver):",
                      ST_H3))
        rows = []
        for fid, e in sorted(latest.items()):
            actor_id = e.get("actor_id") or ""
            cred = ""
            if actor_id and actor_id not in ("service", "anonymous"):
                try:
                    from .auth import users as auth_users
                    u = auth_users.get_user(actor_id)
                    cred = f" [{u.get('credentials_status', '?')}]" \
                        if u else ""
                except Exception:
                    pass
            rows.append([str(fid), str(e.get("decision", "?")),
                         str(e.get("reviewer", "—")),
                         str(e.get("actor_role") or e.get("declared_role")
                             or "role not declared") + cred,
                         str(e.get("timestamp") or "—"),
                         str(e.get("rationale") or "—")])
        out.append(_table(rows, [20 * mm, 20 * mm, 26 * mm, 30 * mm,
                                 28 * mm, 48 * mm], font_size=6))
    if events:
        out.append(_p(f"Review event history: {len(events)} event(s) "
                      "(append-only; earlier decisions are preserved).",
                      ST_SMALL))
    if requests:
        out.append(_p("Evidence requests:", ST_H3))
        rrows = []
        for r in sorted(requests.values(),
                        key=lambda r: r.get("created_at", "")):
            rrows.append([str(r.get("id", "?")),
                          str(r.get("status", "open")),
                          str(r.get("request_type", "other")),
                          str(r.get("finding_id", "?")),
                          str(r.get("description", "")),
                          str(r.get("reviewer", "—"))])
            if r.get("status") == "fulfilled":
                rrows.append(["", "fulfilled detail",
                              f"by {r.get('fulfilled_by', '—')} at "
                              f"{r.get('fulfilled_at', '—')} from run "
                              f"{r.get('submission_run_id', '—')} "
                              f"evidence: {', '.join(r.get('evidence_ids') or [])}",
                              "", "", ""])
        out.append(_table(rrows, [18 * mm, 18 * mm, 26 * mm, 18 * mm,
                                  60 * mm, 26 * mm], font_size=6))
    unreviewed = [f["id"] for f in data["findings"]
                  if f.get("id") not in latest]
    out.append(_p(f"Findings without a human review decision: "
                  f"{len(unreviewed)}"
                  + (f" ({', '.join(unreviewed)})" if unreviewed else ""),
                  ST_SMALL))
    out.append(_p("Finding-level reviews never approve the audit itself; "
                  "whole-audit approval is recorded separately.", ST_SMALL))
    return out


def _comparison(data):
    diff = data["comparison"]
    if not diff:
        return []
    out = [_kv_table([
        ["Previous run", str(diff.get("previous_run", ""))],
        ["Previous decision", str(diff.get("previous_decision", ""))],
    ])]
    for key, label in (("resolved", "Resolved"), ("still_open", "Still open"),
                       ("new", "New"), ("unverified", "Unverified"),
                       ("requires_review", "Requires review"),
                       ("not_applicable", "Not applicable"),
                       ("disputed", "Disputed")):
        items = diff.get(key) or []
        out.append(_p(f"{label}: {len(items)}", ST_H3))
        for m in items[:50]:
            out.append(_p(f"• {m if isinstance(m, str) else m}", ST_BODY))
        if len(items) > 50:
            out.append(_p(f"… and {len(items) - 50} more", ST_SMALL))
    if diff.get("changed_files"):
        out.append(_p("Changed source files: "
                      + ", ".join(diff["changed_files"]), ST_BODY))
    for vc in diff.get("verdict_changes") or []:
        out.append(_p(f"Verdict change {vc.get('claim')}: "
                      f"{vc.get('was')} → {vc.get('now')}", ST_BODY))
    outcomes = [o for o in diff.get("action_outcomes", [])
                if o.get("result") != "still_open"]
    if outcomes:
        out.append(_p("Re-audit action outcomes:", ST_H3))
        for o in outcomes:
            extra = (f" (evidence changed: {', '.join(o['changed_evidence'])})"
                     if o.get("changed_evidence") else "")
            ctr = o.get("closing_test_result")
            extra += f" (closing test: {ctr})" if ctr else ""
            out.append(_p(f"• {o.get('result')}: {o.get('message')} "
                          f"[action: {o.get('action_type') or '—'}, "
                          f"closing test: {o.get('closing_test') or '—'}]{extra}",
                          ST_SMALL))
    return out


def _external_context(data):
    ext = data.get("external_context") or {}
    if not ext:
        return [_p("No external reference context was captured for this "
                   "run.", ST_BODY)]
    if ext.get("status") != "captured":
        return [_p("External reference lookup was unavailable at ingest "
                   "time; no third-party records were used.", ST_BODY)]
    centre = ext.get("project_centre") or {}
    dbinfo = ext.get("db") or {}
    out = [_kv_table([
        ["Captured", str(ext.get("captured_at") or "—")],
        ["Reference DB", f"{dbinfo.get('path', '—')} "
                         f"(sha256 {str(dbinfo.get('sha256') or '—')[:16]}…)"],
        ["Spatial scope", f"{(ext.get('filters') or {}).get('radius_km', '—')} km "
                          f"around {centre.get('lat', '—')}, "
                          f"{centre.get('lon', '—')}"],
        ["Species queried",
         ", ".join(ext.get("species_queried") or []) or "—"],
        ["Datasets used",
         ", ".join(ext.get("datasets_used") or []) or "—"],
        ["Reference records matched", str(ext.get("records_matched", 0))],
    ])]
    counts = ext.get("species_match_counts") or {}
    if counts:
        out.append(_p("Matches per species: " +
                      ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())),
                      ST_SMALL))
    ids = ext.get("external_context_ids") or []
    if ids:
        shown = ", ".join(ids[:25])
        if len(ids) > 25:
            shown += f" (+{len(ids) - 25} more)"
        out.append(_p(f"External context record IDs: {shown}", ST_SMALL))
    out.append(_p("These are third-party reference records — context only, "
                  "never project survey evidence; absence of a match is not "
                  "evidence of absence.", ST_NOTE))
    for lim in ext.get("limitations") or []:
        out.append(_p(f"• Limitation: {lim}", ST_SMALL))
    return out


def _appendix(data, include_precise):
    runtime = data["runtime"]
    backend = data["backend"]
    out = [_kv_table([
        ["FieldProof version", str(config.APP_VERSION)],
        ["Backend build", f"{backend.get('version', 'unknown')} "
                          f"({backend.get('build_sha', 'unknown')})"],
        ["Backend build time", str(backend.get("build_time") or "—")],
        ["Runtime started", str(runtime.get("started_at") or "—")],
        ["Execution mode",
         "offline — scripted placeholders" if data["offline"] else "live"],
        ["Model", f"{config.MODEL}" + (" (offline)" if data["offline"]
                                      else " (live)") if config.MODEL else "—"],
        ["Audit reference", data["run_id"]],
        ["Coordinate disclosure",
         "precise observation locations INCLUDED (explicitly requested)"
         if include_precise else
         "precise observation locations excluded (default)"],
    ])]
    for d in ("This is an evidence audit of submitted documents, not a "
              "scientific certification, regulatory approval or ecological "
              "sign-off.",
              "Deterministic checks verify documentation completeness, "
              "internal consistency and geometry; they cannot judge "
              "ecological adequacy.",
              "Agent verdicts are model output reviewed by a human; offline "
              "mode uses scripted placeholders.",
              "Absence of records is not evidence of absence. Non-detections "
              "apply only to the surveyed periods and routes described.",
              "Species identifications are taken from the submitted records; "
              "a taxonomy match never proves a field identification.",
              "Sensitive species location data should not be exported "
              "publicly."):
        out.append(_p(f"• {d}", ST_BODY))
    return out


def build_story(data: dict, map_payload: dict,
                include_precise_observation_locations: bool = False) -> list:
    """Assemble the full Platypus story for a collected report data dict."""
    info = _status_info(data)
    story = _cover(data, info)
    story += _banner(data, info)

    sections = [
        ("Executive summary", _exec_summary(data)),
        ("Project information", _project_info(data)),
        ("Scope and limitations", _scope(data)),
        ("Guidance and rulebook", _rulebook(data)),
        ("Evidence inventory", _evidence_inventory(data)),
        ("Extraction and execution status", _execution_status(data)),
        ("Survey activity", _surveys(data)),
        ("Geographic assessment", _map_section(
            data, map_payload, include_precise_observation_locations)),
        ("Claim assessments", _claims(data)),
        ("Audit findings", _findings(data)),
        ("Adversarial challenges", _challenges(data)),
        ("Remediation", _remediation(data)),
        ("Human review and evidence requests", _human_review(data)),
        ("External biodiversity reference context", _external_context(data)),
        ("Technical appendix",
         _appendix(data, include_precise_observation_locations)),
    ]
    if data["comparison"]:
        # insert before the appendix
        sections.insert(-1, ("Re-audit comparison", _comparison(data)))
    n = 2
    for title, inner in sections:
        story += _section(n, title, inner)
        n += 1
    return story


# ------------------------------------------------------------------ pdf -----

def build_pdf(run: str,
              include_precise_observation_locations: bool = False) -> str:
    """Generate audit_report.pdf for a run; return the file path.

    Reads only the run's stored snapshot — it never creates an audit job or
    calls the model. The output stays inside the run's output directory.
    """
    data = report_mod.collect_report_data(run)
    payload = mapdata.map_payload(run)
    info = _status_info(data)

    out = (config.OUTPUT / run).resolve()
    root = config.OUTPUT.resolve()
    if out != root and root not in out.parents:
        raise ValueError(f"unsafe run id for PDF output: {run!r}")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "audit_report.pdf"

    doc = SimpleDocTemplate(
        str(path), pagesize=A4,
        rightMargin=42, leftMargin=42, topMargin=58, bottomMargin=48,
        title="FieldProof Ecological Evidence Audit",
        author="FieldProof",
        subject=f"Evidence audit report for run {run}")
    story = build_story(data, payload, include_precise_observation_locations)
    header = {"run_id": run,
              "project": (data["project"].get("folder")
                          or data["project"].get("name") or "")}
    from functools import partial
    maker = partial(_AuditCanvas, header=header,
                    watermark=info["watermark"])
    doc.build(story, canvasmaker=maker)
    return str(path)
