#!/usr/bin/env python3
"""Request and download a GBIF occurrence dataset (authenticated bulk download).

GBIF occurrence downloads are asynchronous: the API accepts a download
request, emails a notification, and the archive becomes available after
processing. This script submits the request, polls the status endpoint until
SUCCEEDED, downloads the Darwin Core Archive ZIP and records the download
DOI/metadata next to it.

Credentials come from the environment — never commit them:

    GBIF_USERNAME       GBIF account username
    GBIF_PASSWORD       GBIF account password
    GBIF_NOTIFICATION_EMAIL  address GBIF notifies when the download is ready

Usage:
    python reference_data/download_gbif_dataset.py \
        --dataset-key 1e266c3d-92ef-4d5a-8e4a-c04742c772c3 \
        --source-id ukbms_butterfly_occurrence_records
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import sys
import time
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
API = "https://api.gbif.org/v1"


def _open(req, timeout=120):
    if _SSL_CTX is not None:
        from urllib.request import build_opener, HTTPSHandler
        return build_opener(HTTPSHandler(context=_SSL_CTX)).open(req, timeout=timeout)
    return urlopen(req, timeout=timeout)


def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _auth_header():
    user = os.getenv("GBIF_USERNAME", "")
    password = os.getenv("GBIF_PASSWORD", "")
    if not user or not password:
        raise SystemExit(
            "GBIF credentials required: set GBIF_USERNAME and GBIF_PASSWORD "
            "(a free GBIF account is needed for occurrence downloads).")
    token = base64.b64encode(f"{user}:{password}".encode()).decode()
    return {"Authorization": f"Basic {token}",
            "Content-Type": "application/json"}


def _request_json(method, url, payload=None, headers=None):
    data = json.dumps(payload).encode() if payload is not None else None
    req = Request(url, data=data, method=method,
                  headers=headers or {"Content-Type": "application/json"})
    with _open(req) as resp:
        body = resp.read()
        text = body.decode()
        try:
            return resp.status, json.loads(text) if text else {}
        except json.JSONDecodeError:
            # GBIF returns the bare download key as plain text on 201.
            return resp.status, {"_raw": text.strip()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset-key", required=True,
                   help="GBIF dataset key to download occurrences for")
    p.add_argument("--download-key", default=None,
                   help="Reuse an existing GBIF download key instead of "
                        "submitting a new request")
    p.add_argument("--source-id", default="ukbms_butterfly_occurrence_records",
                   help="FieldProof source id; output goes to raw/<source-id>/")
    p.add_argument("--format", default="DWCA",
                   choices=["DWCA", "SIMPLE_CSV", "SIMPLE_PARQUET"],
                   help="GBIF download format (default DWCA)")
    p.add_argument("--predicate-type", default="equals",
                   help="GBIF predicate type (default equals)")
    p.add_argument("--predicate-key", default="DATASET_KEY",
                   help="GBIF predicate key (default DATASET_KEY)")
    p.add_argument("--poll-interval", type=int, default=30,
                   help="Seconds between status polls (default 30)")
    p.add_argument("--timeout", type=int, default=7200,
                   help="Max seconds to wait for the download (default 7200)")
    p.add_argument("--data-dir", default=None)
    args = p.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    outdir = data_dir / "raw" / args.source_id
    outdir.mkdir(parents=True, exist_ok=True)

    email = os.getenv("GBIF_NOTIFICATION_EMAIL", "")
    user = os.getenv("GBIF_USERNAME", "")
    headers = _auth_header()

    payload = {
        "creator": user,
        "notification_address": [email] if email else [],
        "sendNotification": bool(email),
        "format": args.format,
        "predicate": {
            "type": args.predicate_type,
            "key": args.predicate_key,
            "value": args.dataset_key,
        },
    }
    if args.download_key:
        key = args.download_key
        print(f"GBIF download resumed: key={key}")
    else:
        status, body = _request_json(
            "POST", f"{API}/occurrence/download/request", payload, headers)
        key = body.get("key") or body.get("_raw", "")
        if status not in (200, 201, 202) or not key:
            raise SystemExit(f"GBIF download request failed ({status}): {body}")
        print(f"GBIF download requested: key={key}")

    deadline = time.time() + args.timeout
    download_url = None
    while time.time() < deadline:
        time.sleep(args.poll_interval)
        try:
            _, info = _request_json(
                "GET", f"{API}/occurrence/download/{key}", headers=headers)
        except HTTPError as exc:
            print(f"status poll HTTP {exc.code}; retrying", file=sys.stderr)
            continue
        except (URLError, TimeoutError, OSError) as exc:
            print(f"status poll error {exc}; retrying", file=sys.stderr)
            continue
        state = info.get("status", "")
        print(f"  status: {state}")
        if state == "SUCCEEDED":
            download_url = (info.get("downloadLink")
                            or f"{API}/occurrence/download/{key}/download")
            break
        if state in ("FAILED", "ABORTED"):
            raise SystemExit(f"GBIF download {state}: {info}")
    if not download_url:
        raise SystemExit("Timed out waiting for the GBIF download.")

    dest = outdir / f"gbif_{args.dataset_key}_{key}.zip"
    existing = dest.stat().st_size if dest.exists() else 0
    dl_headers = {"User-Agent": "FieldProof-ReferenceData-Importer/1.0"}
    if existing:
        dl_headers["Range"] = f"bytes={existing}-"
    req = Request(download_url, headers=dl_headers)
    with _open(req, timeout=600) as resp:
        # Only append when the server honoured the Range request (206);
        # a 200 means it ignored it and we must restart from scratch.
        append = existing and getattr(resp, "status", 200) == 206
        mode = "ab" if append else "wb"
        with dest.open(mode) as f:
            while True:
                block = resp.read(1024 * 1024)
                if not block:
                    break
                f.write(block)
    if dest.stat().st_size < 100:
        dest.unlink(missing_ok=True)
        raise SystemExit("Downloaded file is unexpectedly small; check the GBIF status page.")

    meta = {
        "gbif_download_key": key,
        "dataset_key": args.dataset_key,
        "format": args.format,
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "file": dest.name,
        "bytes": dest.stat().st_size,
        "gbif_status_response": info,
        "note": "GBIF occurrence downloads are DOI-citable; retain this metadata with the archive.",
    }
    (outdir / "gbif_download_metadata.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({"status": "downloaded", "path": str(dest),
                      "bytes": dest.stat().st_size}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
