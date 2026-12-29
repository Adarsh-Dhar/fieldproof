#!/usr/bin/env python3
"""Download BTO WeBS public annual summary data (Open Government Licence).

Fetches the per-species "Annual peak counts" tables from the WeBS Report
Online interface (app.bto.org/webs-reporting, numbers.jsp) for the latest
published report year, plus writes a merged long-format CSV that
``normalize_sources.py`` can read directly.

The interface exposes one CSV per species via ``v2/NumbersExtract`` (or
``v2/NumbersGsmpExtract`` for GSMP-only species). Each response is a wide
table: one row per WeBS site, one column per report year. This script:

* archives every per-species publisher response verbatim inside
  ``source_extracts_<year>.zip`` (members use ``.txt`` so the normaliser
  does not re-parse them),
* merges all species into ``webs_annual_peak_counts.csv`` in long format
  (one row per site x season x species) for the generic ``bto`` adapter,
* records endpoints, parameters and attribution in
  ``webs_annual_summary_provenance.json``.

Usage:
    python reference_data/download_webs_annual_peaks.py [--report-year 2024]
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

try:
    import certifi, ssl as _ssl
    _SSL_CTX = _ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL_CTX = None

HERE = Path(__file__).resolve().parent
BASE = "https://app.bto.org/webs-reporting"
UA = "FieldProof-ReferenceData-Importer/1.0 (WeBS public annual summary; OGL)"
ATTRIBUTION = ("Contains Wetland Bird Survey (WeBS) data from Waterbirds in "
               "the UK {year} © copyright and database right {ry}. WeBS is a "
               "partnership jointly funded by the BTO, RSPB and JNCC, with "
               "fieldwork conducted by volunteers and previous support from WWT.")


def _open(req, timeout=120):
    if _SSL_CTX is not None:
        from urllib.request import build_opener, HTTPSHandler
        return build_opener(HTTPSHandler(context=_SSL_CTX)).open(req, timeout=timeout)
    return urlopen(req, timeout=timeout)


def resolve_data_dir(cli_value=None):
    import os
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _get(path, params=None, timeout=120, retries=3):
    url = f"{BASE}/{path}"
    if params:
        from urllib.parse import urlencode
        url += "?" + urlencode(params)
    last = None
    for attempt in range(retries):
        try:
            req = Request(url, headers={"User-Agent": UA, "ajax": "Y",
                                        "Accept": "*/*"})
            with _open(req, timeout=timeout) as resp:
                return resp.read()
        except (HTTPError, URLError, TimeoutError) as exc:
            last = exc
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"GET {url} failed: {last}")


_OPTION_RE = re.compile(r'<option\b[^>]*>.*?</option>', re.S)
_ATTR_RES = {
    "code": re.compile(r'\bvalue="?([^"\s>]+)"?'),
    "reg": re.compile(r'\bdata-reg="([^"]*)"'),
    "gsmp": re.compile(r'\bdata-gsmp="([^"]*)"'),
    "taxon": re.compile(r'\bdata-taxon="([^"]*)"'),
}


def _attr(tag, key):
    m = _ATTR_RES[key].search(tag)
    return m.group(1) if m else ""


def fetch_species_list(report_year):
    raw = _get("v2/NumbersUniqueSpecies",
               {"reported_year": report_year}).decode("utf-8", "replace")
    data = json.loads(raw)
    html = data.get("speciesList", "")
    species = []
    for m in _OPTION_RE.finditer(html):
        tag = m.group(0)
        # option text sits between the '>' ending the open tag and '</option>'
        name = tag.split(">", 1)[1].rsplit("</option>", 1)[0].strip()
        code = _attr(tag, "code")
        if not code:
            continue
        species.append({
            "code": code,
            "common_name": name,
            "scientific_name": _attr(tag, "taxon"),
            "summer_migrant": _attr(tag, "reg") or "n",
            "gsmp": _attr(tag, "gsmp").upper() == "Y",
        })
    return species


def parse_extract(text):
    """Parse one NumbersExtract CSV response -> (preamble_lines, header, rows).

    The publisher response begins with quoted attribution/preamble lines,
    then the real header row starting with ``"Site"``.
    """
    lines = text.splitlines()
    header_idx = None
    for i, line in enumerate(lines):
        if line.lstrip().startswith('"Site"'):
            header_idx = i
            break
    if header_idx is None:
        raise ValueError("no 'Site' header row found in extract")
    preamble = [l for l in lines[:header_idx] if l.strip()]
    reader = csv.reader(io.StringIO("\n".join(lines[header_idx:])))
    header = next(reader)
    rows = [r for r in reader if r and any(c.strip() for c in r)]
    return preamble, header, rows


def season_columns(header):
    """Year-season column names like '1966/67' ... '2024/25'."""
    return [h.strip().strip('"') for h in header[3:]
            if re.match(r"^\d{4}/\d{2}$", h.strip().strip('"'))]


def extract_params(sp, report_year):
    # NumbersGsmpExtract returns an empty table for these species (GSMP counts
    # are not published as per-site annual peaks); the WeBS peak-count table
    # for every species, GSMP-listed or not, comes from NumbersExtract — this
    # also matches the interface default (#gsmp checkbox ships unchecked).
    endpoint = "v2/NumbersExtract"
    return endpoint, {
        "reported_year": report_year,
        "inc_supps": "y",
        "birdy": "",
        "taxonsort": "y",
        "area": "0",
        "habicat": "0",
        "loc_id": "",
        "reg_label": "",
        "species_code": sp["code"],
        "summer_migrant": sp["summer_migrant"],
        "up": int(time.time() * 1000),
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--report-year", type=int, default=2024,
                    help="WeBS report year (e.g. 2024 -> 2024/25 report)")
    ap.add_argument("--data-dir", default=None)
    ap.add_argument("--limit", type=int, default=0,
                    help="Only fetch the first N species (for testing)")
    ap.add_argument("--species-codes", default="",
                    help="Comma-separated species codes to fetch (default: all)")
    ap.add_argument("--append", action="store_true",
                    help="Append to existing webs_annual_peak_counts.csv and "
                         "source_extracts zip instead of overwriting")
    args = ap.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    outdir = data_dir / "raw" / "bto_webs_public_annual_summary"
    outdir.mkdir(parents=True, exist_ok=True)

    species = fetch_species_list(args.report_year)
    if args.species_codes:
        wanted = {c.strip() for c in args.species_codes.split(",") if c.strip()}
        species = [s for s in species if s["code"] in wanted]
    if args.limit:
        species = species[:args.limit]
    print(f"{len(species)} species in WeBS report {args.report_year}")

    zip_path = outdir / f"source_extracts_{args.report_year}.zip"
    merged_path = outdir / "webs_annual_peak_counts.csv"
    prov_path = outdir / "webs_annual_summary_provenance.json"

    base_rows = 0
    base_extracts = 0
    old_prov = {}
    if args.append and prov_path.exists():
        try:
            old_prov = json.loads(prov_path.read_text(encoding="utf-8"))
            base_rows = int(old_prov.get("merged_rows", 0))
            base_extracts = int(old_prov.get("extract_files", 0))
        except Exception:
            pass

    n_files = base_extracts
    total_rows = base_rows
    new_failures = []
    first_header = None
    seasons = list(old_prov.get("season_columns", []))

    zip_mode = "a" if args.append else "w"
    csv_mode = "a" if args.append else "w"
    write_header = not args.append
    with zipfile.ZipFile(zip_path, zip_mode,
                         zipfile.ZIP_DEFLATED) as zf, \
            merged_path.open(csv_mode, newline="", encoding="utf-8") as mf:
        writer = csv.writer(mf)
        if write_header:
            writer.writerow(["species_code", "scientific_name", "common_name",
                             "site", "county", "country", "season",
                             "peak_count", "report_year"])
        for idx, sp in enumerate(species, 1):
            endpoint, params = extract_params(sp, args.report_year)
            try:
                body = _get(endpoint, params)
                text = body.decode("cp1252", "replace")
            except Exception as exc:
                new_failures.append({"species": sp, "error": str(exc)})
                print(f"[{idx}/{len(species)}] {sp['common_name']}: FAILED {exc}")
                continue
            try:
                preamble, header, rows = parse_extract(text)
            except Exception as exc:
                new_failures.append({"species": sp, "error": f"parse: {exc}"})
                print(f"[{idx}/{len(species)}] {sp['common_name']}: PARSE FAIL {exc}")
                continue
            if first_header is None:
                first_header = header
                seasons = season_columns(header)
            # archive the verbatim publisher response bytes (.txt extension
            # so the normaliser does not re-ingest the wide per-species files)
            zf.writestr(f"{sp['code']}.txt", body)
            n_files += 1
            # year columns start at index 3
            year_cols = [(j, h.strip().strip('"')) for j, h in
                         enumerate(header) if re.match(
                             r"^\d{4}/\d{2}$", h.strip().strip('"'))]
            for r in rows:
                site = r[0].strip().strip('"') if len(r) > 0 else ""
                county = r[1].strip().strip('"') if len(r) > 1 else ""
                country = r[2].strip().strip('"') if len(r) > 2 else ""
                if not site:
                    continue
                for j, season in year_cols:
                    if j >= len(r):
                        continue
                    val = r[j].strip().strip('"')
                    if val == "":
                        continue
                    writer.writerow([sp["code"], sp["scientific_name"],
                                     sp["common_name"], site, county,
                                     country, season, val,
                                     f"{args.report_year}/{str(args.report_year + 1)[-2:]}"])
                    total_rows += 1
            if idx % 25 == 0 or idx == len(species):
                print(f"[{idx}/{len(species)}] {sp['common_name']}: "
                      f"{len(rows)} site rows, total long rows {total_rows}")

    ry = f"{args.report_year}/{str(args.report_year + 1)[-2:]}"
    prov = {
        "source_id": "bto_webs_public_annual_summary",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "report_year": args.report_year,
        "webs_year": ry,
        "interface": f"{BASE}/numbers.jsp (v2/NumbersExtract / v2/NumbersGsmpExtract)",
        "species_endpoint": f"{BASE}/v2/NumbersUniqueSpecies",
        "extract_parameters": {
            "inc_supps": "y", "birdy": "", "taxonsort": "y", "area": "0",
            "habicat": "0", "loc_id": "", "reg_label": "",
            "summer_migrant": "<per-species data-reg>",
        },
        "species_count": (int(old_prov.get("species_count", 0))
                          if args.append else len(species)),
        "extract_files": n_files,
        "failures": new_failures,
        "merged_rows": total_rows,
        "season_columns": seasons,
        "merged_file": "webs_annual_peak_counts.csv",
        "extract_archive": zip_path.name,
        "licence": "Open Government Licence v3.0",
        "attribution": ATTRIBUTION.format(year=ry, ry=datetime.now().year),
        "notes": [
            "Annual peak site counts per species per WeBS year; one row per "
            "site x season x species in webs_annual_peak_counts.csv.",
            "Supplementary peak counts are not included in the interface "
            "downloads (publisher limitation).",
            "Blank cells in the wide extracts (no count recorded) are "
            "omitted; zero counts are retained.",
            "The 'Current 5yr Mean' column is a derived mean, not a peak "
            "count, and is preserved only inside the per-species extracts "
            "in the zip archive.",
            "WeBS site totals (principal.jsp) are view-only in the interface "
            "and are not bulk-exported.",
        ],
    }
    prov_path.write_text(json.dumps(prov, indent=2), encoding="utf-8")
    print(f"Done: {n_files} extracts, {total_rows} long rows, "
          f"{len(new_failures)} failures -> {merged_path}")
    if new_failures:
        print("Failures:", json.dumps(new_failures[:10], indent=1))
    return 0 if not new_failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
