#!/usr/bin/env python3
"""Download files attached to a Zenodo record (e.g. the BTO Bird Atlas).

Reads ``https://zenodo.org/api/records/<id>``, downloads each file via the
record's file-content endpoint, verifies the published checksum and saves the
record metadata + licence next to the files.

Usage:
    python reference_data/download_zenodo_record.py --record-id 10599935 \
        --source-id bto_bird_atlas_2007_11
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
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


def _open(req, timeout=300):
    if _SSL_CTX is not None:
        from urllib.request import build_opener, HTTPSHandler
        return build_opener(HTTPSHandler(context=_SSL_CTX)).open(req, timeout=timeout)
    return urlopen(req, timeout=timeout)


def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _fetch_json(url):
    req = Request(url, headers={"User-Agent": "FieldProof-ReferenceData-Importer/1.0",
                                "Accept": "application/json"})
    with _open(req, timeout=60) as resp:
        return json.loads(resp.read().decode())


def _checksum_ok(path: Path, checksum: str) -> bool:
    """Zenodo checksums look like 'md5:<hex>' or 'sha256:<hex>'."""
    if not checksum or ":" not in checksum:
        return True  # nothing to verify against
    algo, expected = checksum.split(":", 1)
    if algo not in ("md5", "sha256"):
        return True
    h = hashlib.new(algo)
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest() == expected


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--record-id", required=True, help="Zenodo record id")
    p.add_argument("--source-id", default="bto_bird_atlas_2007_11",
                   help="FieldProof source id; files land in raw/<source-id>/")
    p.add_argument("--data-dir", default=None)
    args = p.parse_args()

    data_dir = resolve_data_dir(args.data_dir)
    outdir = data_dir / "raw" / args.source_id
    outdir.mkdir(parents=True, exist_ok=True)

    record = _fetch_json(f"https://zenodo.org/api/records/{args.record_id}")
    meta = {
        "zenodo_record_id": args.record_id,
        "title": record.get("metadata", {}).get("title"),
        "doi": record.get("doi"),
        "license": (record.get("metadata", {}).get("license") or {}).get("id"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "files": [],
    }
    files = record.get("files", [])
    if not files:
        raise SystemExit(f"Zenodo record {args.record_id} lists no files.")
    for entry in files:
        key = entry.get("key")
        checksum = entry.get("checksum", "")
        if not key:
            continue
        url = f"https://zenodo.org/api/records/{args.record_id}/files/{key}/content"
        dest = outdir / key
        if dest.exists() and _checksum_ok(dest, checksum):
            status = "already_present"
        else:
            tmp = dest.with_suffix(dest.suffix + ".part")
            req = Request(url, headers={"User-Agent": "FieldProof-ReferenceData-Importer/1.0"})
            try:
                with _open(req) as resp, tmp.open("wb") as f:
                    while True:
                        block = resp.read(1 << 20)
                        if not block:
                            break
                        f.write(block)
                if not _checksum_ok(tmp, checksum):
                    tmp.unlink(missing_ok=True)
                    raise RuntimeError(f"checksum mismatch for {key} ({checksum})")
                os.replace(tmp, dest)
                status = "downloaded"
            except Exception as exc:
                tmp.unlink(missing_ok=True)
                print(f"FAILED {key}: {exc}", file=sys.stderr)
                continue
        meta["files"].append({"key": key, "bytes": dest.stat().st_size,
                              "checksum": checksum, "status": status})
        print(f"{status:16} {key} ({dest.stat().st_size} bytes)")

    (outdir / "zenodo_record_metadata.json").write_text(
        json.dumps(meta, indent=2), encoding="utf-8")
    print(json.dumps({"status": "done", "record": args.record_id,
                      "files": len(meta["files"]),
                      "outdir": str(outdir)}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
