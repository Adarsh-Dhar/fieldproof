#!/usr/bin/env python3
"""Download openly licensed FieldProof reference datasets from their publishers.

Examples:
  python reference_data/download_sources.py --list
  python reference_data/download_sources.py --source national_woodland_bat_survey_2021_2024
  python reference_data/download_sources.py --source uk_poms_pan_trap_2017_2023 --source uk_poms_fit_counts_2017_2023
  python reference_data/download_sources.py --all-open

The full EA archives can be large. Download selectively if disk/bandwidth is limited.
This tool does not bypass login, licence, fee or data-sharing controls.
"""
from __future__ import annotations
import argparse, hashlib, json, os, sys, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen, build_opener, HTTPSHandler
from urllib.error import HTTPError, URLError

try:
    import certifi, ssl as _ssl
    _SSL_CTX = _ssl.create_default_context(cafile=certifi.where())
except Exception:
    _SSL_CTX = None


def _open(req, timeout):
    """urlopen with a certifi-backed TLS context when available — some
    Python installs (e.g. python.org framework builds) ship without a
    usable system CA bundle."""
    if _SSL_CTX is not None:
        return build_opener(HTTPSHandler(context=_SSL_CTX)).open(req, timeout=timeout)
    return urlopen(req, timeout=timeout)

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "sources.json"


def resolve_data_dir(cli_value=None):
    """Mutable data root: --data-dir > FIELDPROOF_REFERENCE_DATA_DIR > pack dir."""
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


RAW = HERE / "raw"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def load_sources():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["sources"]


def download_one(source: dict, overwrite: bool = False) -> dict:
    if source.get("download_via"):
        return {"source_id": source["id"], "status": "not_auto_downloadable",
                "reason": f"Use {source['download_via']} for this source."}
    url = source.get("download_url")
    if not url or source.get("access") not in ("open_download", "open_download_with_attribution"):
        return {"source_id": source["id"], "status": "not_auto_downloadable", "reason": "Source requires account, request, paid quote, API location query, scripted download or manual licence review."}
    outdir = RAW / source["id"]
    outdir.mkdir(parents=True, exist_ok=True)
    filename = source.get("filename") or "source_download.bin"
    dest = outdir / filename
    if dest.exists() and not overwrite:
        try:
            rel = str(dest.relative_to(RAW.parent))
        except ValueError:
            rel = str(dest)
        return {"source_id": source["id"], "status": "already_present", "path": rel, "bytes": dest.stat().st_size, "sha256": sha256_file(dest)}
    tmp = dest.with_suffix(dest.suffix + ".part")
    request = Request(url, headers={"User-Agent": "FieldProof-ReferenceData-Importer/1.0 (research data integration; respect publisher terms)", "Accept": "*/*"})
    try:
        with _open(request, timeout=90) as response, tmp.open("wb") as target:
            status = getattr(response, "status", 200)
            if status < 200 or status >= 300:
                raise RuntimeError(f"Publisher returned HTTP {status}")
            while True:
                block = response.read(1024 * 1024)
                if not block:
                    break
                target.write(block)
        if tmp.stat().st_size < 16:
            raise RuntimeError("Downloaded response is unexpectedly small; it may be an error page.")
        # Basic file signature guard: refuse HTML error pages masquerading as datasets.
        with tmp.open("rb") as f:
            head = f.read(512).lstrip().lower()
        if head.startswith(b"<!doctype html") or head.startswith(b"<html"):
            raise RuntimeError("Publisher returned HTML rather than a dataset file.")
        os.replace(tmp, dest)
        try:
            rel = str(dest.relative_to(RAW.parent))
        except ValueError:
            rel = str(dest)
        return {"source_id": source["id"], "status": "downloaded", "path": rel, "bytes": dest.stat().st_size, "sha256": sha256_file(dest), "downloaded_at": datetime.now(timezone.utc).isoformat()}
    except Exception as exc:
        try: tmp.unlink(missing_ok=True)
        except Exception: pass
        return {"source_id": source["id"], "status": "failed", "error": f"{type(exc).__name__}: {exc}", "url": url}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--list", action="store_true", help="List registered sources and their access modes.")
    p.add_argument("--source", action="append", default=[], help="Source id; may be repeated.")
    p.add_argument("--all-open", action="store_true", help="Download all sources marked as open download (large files included).")
    p.add_argument("--overwrite", action="store_true", help="Replace files already downloaded.")
    p.add_argument("--data-dir", default=None,
                   help="Persistent data root for raw/, reports/ "
                        "(default: FIELDPROOF_REFERENCE_DATA_DIR or the pack directory)")
    args = p.parse_args()
    global RAW
    data_dir = resolve_data_dir(args.data_dir)
    RAW = data_dir / "raw"
    reports_dir = data_dir / "reports"
    sources = load_sources()
    if args.list:
        for s in sources:
            print(f"{s['id']:52} {s.get('access','')}")
        return 0
    by_id = {s["id"]: s for s in sources}
    if args.all_open:
        selected = [s for s in sources if s.get("access") in ("open_download", "open_download_with_attribution")]
    elif args.source:
        unknown = [sid for sid in args.source if sid not in by_id]
        if unknown:
            print("Unknown source id(s): " + ", ".join(unknown), file=sys.stderr)
            return 2
        selected = [by_id[sid] for sid in args.source]
    else:
        p.error("Choose --list, one or more --source values, or --all-open")
    results = [download_one(s, args.overwrite) for s in selected]
    report = {"created_at": datetime.now(timezone.utc).isoformat(),
              "data_dir": str(data_dir), "results": results}
    reports_dir.mkdir(parents=True, exist_ok=True)
    report_path = reports_dir / "download_report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    for r in results:
        print(f"{r['status']:22} {r['source_id']}" + (f" — {r.get('path')}" if r.get('path') else f" — {r.get('error',r.get('reason',''))}"))
    print(f"Report: {report_path}")
    return 0 if all(r["status"] in ("downloaded", "already_present") for r in results) else 1

if __name__ == "__main__":
    raise SystemExit(main())
