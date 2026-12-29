#!/usr/bin/env python3
"""Download a public GBIF dataset's occurrences via the synchronous search API.

Unlike ``download_gbif_dataset.py`` (authenticated asynchronous bulk
downloads that require an account and email notification), this script uses
the unauthenticated ``/v1/occurrence/search`` endpoint and paginates with
``limit``/``offset`` until ``endOfRecords``. It is intended for openly
published datasets such as the PTES National Dormouse Database and National
Water Vole Monitoring Programme copies on GBIF.

Outputs (under the reference data dir):
- ``normalized/<source_id>_occurrences.csv`` — common FieldProof schema,
  consumed by ``normalize_sources.py`` via the ``gbif_occurrence_search``
  normalizer.
- ``raw/<source_id>/occurrences.jsonl`` — every raw GBIF occurrence object,
  one per line, for provenance.
- ``raw/<source_id>/gbif_dataset_metadata.json`` — dataset licence, DOI and
  citation recorded at download time.

Usage:
    python reference_data/download_gbif_occurrences.py \
        --dataset-key e21033eb-b5b1-4043-a035-abf57e65efe7 \
        --source-id gbif_ptes_ndd_public
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

try:
    import certifi, ssl as _ssl
    _SSL_CTX = _ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL_CTX = None

HERE = Path(__file__).resolve().parent
API = "https://api.gbif.org/v1"
PAGE_SIZE = 300  # GBIF occurrence/search maximum

COLS = [
    "record_id", "source_id", "source_record_id", "source_provider",
    "dataset_title", "record_kind", "taxon_group", "scientific_name",
    "common_name", "event_date", "occurrence_status", "basis_of_record",
    "verification_status", "latitude", "longitude",
    "coordinate_uncertainty_m", "licence", "licence_url", "attribution",
    "dataset_url", "record_url", "retrieved_at", "raw_properties_json",
    "not_project_survey_evidence",
]


def _open(req, timeout=120):
    if _SSL_CTX is not None:
        from urllib.request import build_opener, HTTPSHandler
        return build_opener(HTTPSHandler(context=_SSL_CTX)).open(req, timeout=timeout)
    return urlopen(req, timeout=timeout)


def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _get_json(url, timeout):
    req = Request(url, headers={
        "User-Agent": "FieldProof-ReferenceData-Importer/1.0",
        "Accept": "application/json",
    })
    for attempt in range(4):
        try:
            with _open(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except HTTPError as exc:
            if exc.code == 429 or exc.code >= 500:
                time.sleep(2 ** attempt * 5)
                continue
            raise
        except (URLError, TimeoutError):
            time.sleep(2 ** attempt * 5)
    raise RuntimeError(f"GBIF request failed after retries: {url}")


def _first(*vals):
    for v in vals:
        if v is not None and v != "":
            return v
    return ""


def fetch_dataset_metadata(dataset_key, timeout):
    return _get_json(f"{API}/dataset/{dataset_key}", timeout)


def iter_occurrence_pages(dataset_key, max_records, timeout, page_delay):
    """Yield (offset, results, count, end_of_records) page tuples."""
    offset = 0
    count = None
    while True:
        params = {"datasetKey": dataset_key, "limit": PAGE_SIZE,
                  "offset": offset}
        payload = _get_json(
            f"{API}/occurrence/search?{urlencode(params)}", timeout)
        results = payload.get("results") or []
        if not isinstance(results, list):
            raise RuntimeError("Unexpected GBIF response structure")
        count = payload.get("count", count)
        end = payload.get("endOfRecords")
        yield offset, results, count, end
        offset += len(results)
        if end or not results:
            return
        if count is not None and offset >= count:
            return
        if max_records is not None and offset >= max_records:
            return
        time.sleep(page_delay)


def occurrence_to_row(item, source_id, dataset_meta, dataset_key,
                      retrieved_at):
    """Map one GBIF occurrence object to the common FieldProof columns."""
    key = item.get("key") or item.get("gbifID")
    occ_id = item.get("occurrenceID") or ""
    license_ = _first(item.get("license"),
                      (dataset_meta or {}).get("license"))
    citation = ((dataset_meta or {}).get("citation") or {}).get("text", "")
    rights = _first(item.get("rightsHolder"),
                    item.get("recordedBy"),
                    (dataset_meta or {}).get("title"))
    dynamic = item.get("dynamicProperties") or {}
    if not isinstance(dynamic, dict):
        dynamic = {}
    record_type = dynamic.get("RecordType") or ""
    reliability = dynamic.get("RecordTypeReliability") or ""
    basis = _first(item.get("basisOfRecord"), record_type)
    return {
        "record_id": f"GBIF:{key}",
        "source_id": source_id,
        "source_record_id": _first(occ_id, key),
        "source_provider": rights or "GBIF.org",
        "dataset_title": _first(item.get("datasetName"),
                                (dataset_meta or {}).get("title")),
        "record_kind": "occurrence",
        "taxon_group": _first(item.get("class"), item.get("phylum"),
                              item.get("kingdom")),
        "scientific_name": _first(item.get("species"),
                                  item.get("scientificName")),
        "common_name": item.get("vernacularName") or "",
        "event_date": item.get("eventDate") or _first(
            item.get("year"), item.get("month"), item.get("day")),
        "occurrence_status": item.get("occurrenceStatus") or "",
        "basis_of_record": basis,
        # GBIF has no verification field; RecordTypeReliability is a
        # publisher quality class (Good/Fair/Poor) kept verbatim in
        # raw_properties_json rather than overstated as verification.
        "verification_status": "not_supplied",
        "latitude": _first(item.get("decimalLatitude"),
                           item.get("latitude")),
        "longitude": _first(item.get("decimalLongitude"),
                            item.get("longitude")),
        "coordinate_uncertainty_m": _first(
            item.get("coordinateUncertaintyInMeters"),
            item.get("coordinateUncertainty")),
        "licence": license_,
        "licence_url": license_ if str(license_).startswith("http") else "",
        "attribution": " ".join(x for x in (rights, citation) if x)
                      or "GBIF.org",
        "dataset_url": f"https://www.gbif.org/dataset/{dataset_key}",
        "record_url": (f"https://www.gbif.org/occurrence/{key}"
                       if key else ""),
        "retrieved_at": retrieved_at,
        "raw_properties_json": json.dumps(item, ensure_ascii=False,
                                          separators=(",", ":"), default=str),
        "not_project_survey_evidence": True,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset-key", required=True)
    p.add_argument("--source-id", required=True,
                   help="sources.json id this download belongs to")
    p.add_argument("--max-records", type=int, default=None,
                   help="Stop after this many records (default: all)")
    p.add_argument("--page-delay", type=float, default=0.5,
                   help="Seconds between paginated requests")
    p.add_argument("--timeout", type=float,
                   default=float(os.getenv(
                       "FIELDPROOF_GBIF_TIMEOUT_SECONDS", "60")))
    p.add_argument("--data-dir", default=None,
                   help="Reference data root (default: "
                        "FIELDPROOF_REFERENCE_DATA_DIR or the pack dir)")
    args = p.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    retrieved_at = datetime.now(timezone.utc).date().isoformat()

    print(f"Fetching dataset metadata for {args.dataset_key} ...")
    dataset_meta = fetch_dataset_metadata(args.dataset_key, args.timeout)

    raw_dir = data_dir / "raw" / args.source_id
    raw_dir.mkdir(parents=True, exist_ok=True)
    (raw_dir / "gbif_dataset_metadata.json").write_text(
        json.dumps({
            "dataset_key": args.dataset_key,
            "title": dataset_meta.get("title"),
            "license": dataset_meta.get("license"),
            "doi": dataset_meta.get("doi"),
            "citation": (dataset_meta.get("citation") or {}).get("text"),
            "publisher": dataset_meta.get("publisher"),
            "retrieved_at": retrieved_at,
        }, indent=2, ensure_ascii=False), encoding="utf-8")

    out_csv = data_dir / "normalized" / f"{args.source_id}_occurrences.csv"
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    jsonl_path = raw_dir / "occurrences.jsonl"

    total = 0
    announced = None
    malformed = 0
    with out_csv.open("w", newline="", encoding="utf-8") as cf, \
            jsonl_path.open("w", encoding="utf-8") as jf:
        writer = csv.DictWriter(cf, fieldnames=COLS)
        writer.writeheader()
        for _offset, results, count, end in iter_occurrence_pages(
                args.dataset_key, args.max_records, args.timeout,
                args.page_delay):
            announced = count if count is not None else announced
            for item in results:
                if not isinstance(item, dict) or item.get("key") is None:
                    malformed += 1
                    continue
                writer.writerow(occurrence_to_row(
                    item, args.source_id, dataset_meta,
                    args.dataset_key, retrieved_at))
                jf.write(json.dumps(item, ensure_ascii=False,
                                    separators=(",", ":"), default=str)
                         + "\n")
                total += 1
            print(f"  offset={_offset} page={len(results)} "
                  f"total={total} count={announced}", flush=True)

    print(f"Saved {total} GBIF occurrence records to {out_csv}")
    print(f"Raw occurrence JSONL: {jsonl_path}")
    if announced is not None and total < announced:
        print(f"NOTE: dataset advertises {announced} records; "
              f"only {total} retrieved "
              f"(--max-records or early endOfRecords).")
    if malformed:
        print(f"NOTE: skipped {malformed} malformed occurrence objects.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
