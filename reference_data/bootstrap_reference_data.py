#!/usr/bin/env python3
"""Populate the FieldProof biodiversity reference database from publishers.

This is the fresh-deployment path: download every open source, optionally add a
bounded NBN Atlas occurrence search for a project location, normalize with the
configured per-source cap, import into SQLite and validate the result.

Examples:
  python reference_data/bootstrap_reference_data.py --max-rows-per-source 50000
  python reference_data/bootstrap_reference_data.py \
      --nbn-lat 51.42 --nbn-lon -0.57 --nbn-max-records 3000 --accept-nbn-terms
  docker compose run --rm --build backend python reference_data/bootstrap_reference_data.py \
      --nbn-lat 51.42 --nbn-lon -0.57 --nbn-max-records 3000 --accept-nbn-terms
"""
from __future__ import annotations
import argparse, json, os, subprocess, sys
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent


def resolve_data_dir(cli_value=None):
    return Path(cli_value or os.getenv(
        "FIELDPROOF_REFERENCE_DATA_DIR", str(HERE))).resolve()


def _script(name: str) -> Path:
    return HERE / name


def _run_step(name: str, args: list[str], data_dir: Path, timeout: int) -> dict:
    cmd = [sys.executable, str(_script(name)), "--data-dir", str(data_dir), *args]
    env = dict(os.environ)
    env["FIELDPROOF_REFERENCE_DATA_DIR"] = str(data_dir)
    env.setdefault("FIELDPROOF_REFERENCE_DB", str(data_dir / "fieldproof_reference_data.sqlite"))
    proc = subprocess.run(cmd, cwd=HERE, env=env, capture_output=True, text=True,
                          timeout=timeout)
    return {"name": name, "command": " ".join(cmd), "returncode": proc.returncode,
            "stdout_tail": proc.stdout[-4000:], "stderr_tail": proc.stderr[-4000:]}


def _json_from_stdout(stdout: str):
    text = stdout.strip()
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        pass
    start = text.rfind("\n{")
    if start >= 0:
        try:
            return json.loads(text[start + 1:])
        except ValueError:
            return None
    return None


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--data-dir", default=None,
                   help="Persistent data root (default: FIELDPROOF_REFERENCE_DATA_DIR or reference_data/)")
    p.add_argument("--max-rows-per-source", type=int, default=50000,
                   help="Uniform sample cap per source for the normalizer (default: 50000)")
    p.add_argument("--full", action="store_true",
                   help="Do not cap rows per source (can produce a very large database)")
    p.add_argument("--max-row-bytes", type=int,
                   default=int(os.getenv("FIELDPROOF_REFERENCE_MAX_ROW_BYTES", "1048576")),
                   help="Importer per-row payload cap in bytes (default: 1 MiB)")
    p.add_argument("--skip-download", action="store_true",
                   help="Skip publisher downloads; use existing raw/ files only")
    p.add_argument("--reuse-normalized", action="store_true",
                   help="Skip downloads, normalize and import; only re-run "
                        "validate_pack.py against the existing normalized CSV "
                        "and SQLite DB (refreshes reports/last_import.json)")
    p.add_argument("--allow-empty", action="store_true",
                   help="Allow the pipeline to finish with zero imported records")
    p.add_argument("--overwrite", action="store_true",
                   help="Re-download files even when already present")
    p.add_argument("--nbn-lat", type=float, default=None)
    p.add_argument("--nbn-lon", type=float, default=None)
    p.add_argument("--nbn-radius-km", type=float, default=5.0, choices=[0.1, 0.5, 1, 2, 5, 10])
    p.add_argument("--nbn-max-records", type=int, default=3000)
    p.add_argument("--nbn-timeout", type=float,
                   default=float(os.getenv("FIELDPROOF_NBN_TIMEOUT_SECONDS", "45")))
    p.add_argument("--accept-nbn-terms", action="store_true",
                   help="Confirm NBN Atlas terms were read before fetching the optional bounded occurrence adapter")
    p.add_argument("--accept-partial", action="store_true",
                   help="Accept a partial import when REQUIRED source "
                        "downloads failed; the report keeps 'partial' "
                        "status (never 'completed')")
    p.add_argument("--step-timeout", type=int, default=int(os.getenv(
        "FIELDPROOF_REFERENCE_BOOTSTRAP_TIMEOUT", "7200")),
        help="Per-step timeout in seconds (default: 7200)")
    args = p.parse_args()

    if (args.nbn_lat is None) != (args.nbn_lon is None):
        p.error("--nbn-lat and --nbn-lon must be provided together")
    if args.nbn_lat is not None and not args.accept_nbn_terms:
        p.error("NBN Atlas terms must be accepted with --accept-nbn-terms")
    if args.max_rows_per_source < 1:
        p.error("--max-rows-per-source must be >= 1")

    data_dir = resolve_data_dir(args.data_dir)
    db_path = Path(os.getenv("FIELDPROOF_REFERENCE_DB",
                             str(data_dir / "fieldproof_reference_data.sqlite")))
    steps = []

    if args.reuse_normalized:
        steps.append(_run_step("validate_pack.py", ["--db", str(db_path)],
                               data_dir, args.step_timeout))
    else:
        if not args.skip_download:
            dl_args = ["--all-open"]
            if args.overwrite:
                dl_args.append("--overwrite")
            steps.append(_run_step("download_sources.py", dl_args, data_dir, args.step_timeout))

        if args.nbn_lat is not None:
            steps.append(_run_step("download_nbn_occurrences.py", [
                "--lat", str(args.nbn_lat), "--lon", str(args.nbn_lon),
                "--radius-km", str(args.nbn_radius_km),
                "--max-records", str(args.nbn_max_records),
                "--timeout", str(args.nbn_timeout),
                "--accept-nbn-terms",
            ], data_dir, args.step_timeout))

        norm_args = []
        if not args.full:
            norm_args += ["--max-rows-per-source", str(args.max_rows_per_source)]
        steps.append(_run_step("normalize_sources.py", norm_args, data_dir, args.step_timeout))
        steps.append(_run_step("import_into_sqlite.py", [
            "--replace", "--db", str(db_path), "--max-row-bytes", str(args.max_row_bytes),
        ], data_dir, args.step_timeout))
        steps.append(_run_step("validate_pack.py", ["--db", str(db_path)], data_dir, args.step_timeout))

    import_step = next((s for s in steps if s["name"] == "import_into_sqlite.py"), {})
    import_summary = _json_from_stdout(import_step.get("stdout_tail", ""))
    # stdout_tail is truncated; recover the full summary from the report file.
    summary_path = data_dir / "reports" / "import_summary.json"
    if summary_path.is_file():
        import_summary = _read_json_file(summary_path) or import_summary

    # ---- provisioning status -------------------------------------------------
    # completed: every step succeeded and the import is non-empty.
    # partial:   only OPTIONAL downloads failed (or --accept-partial was
    #            given for required failures) but import+validation passed.
    # failed:    a required download, normalise/import or validation step
    #            failed, or the import was empty.
    manifest_sources = {}
    for candidate in (data_dir / "sources.json", HERE / "sources.json"):
        try:
            manifest = json.loads(candidate.read_text(encoding="utf-8"))
            manifest_sources = {s.get("id"): s
                                for s in manifest.get("sources", [])}
            break
        except (OSError, ValueError):
            continue

    download_step = next((s for s in steps if s["name"] == "download_sources.py"), None)
    download_report = (_read_json_file(data_dir / "reports" / "download_report.json") or {}
                       if download_step else {})
    dl_results = download_report.get("results", [])

    def _is_optional(source_id):
        src = manifest_sources.get(source_id) or {}
        return bool(src.get("optional"))

    failed_downloads = [r for r in dl_results if r.get("status") == "failed"]
    required_failures = [r["source_id"] for r in failed_downloads
                         if not _is_optional(r.get("source_id"))]
    optional_failures = [r["source_id"] for r in failed_downloads
                         if _is_optional(r.get("source_id"))]
    # Sources the download step never attempted are 'missing' — relevant
    # only when a download actually ran (--skip-download / --reuse-
    # normalized intentionally reuse existing raw data).
    attempted = {r.get("source_id") for r in dl_results}
    missing_sources = (sorted(
        sid for sid in manifest_sources
        if manifest_sources[sid].get("access")
        in ("open_download", "open_download_with_attribution")
        and sid not in attempted) if download_step else [])

    pipeline_ok = all(s["returncode"] == 0 for s in steps
                      if s["name"] != "download_sources.py")
    download_step_ok = (download_step is None
                        or download_step["returncode"] in (0, 1))
    import_summary = import_summary or {}
    empty_import = (import_summary.get("records_imported") == 0
                    and not args.allow_empty)

    nbn_step = next((s for s in steps
                     if s["name"] == "download_nbn_occurrences.py"), None)
    nbn_failed = nbn_step is not None and nbn_step["returncode"] != 0

    if not pipeline_ok or not download_step_ok or empty_import:
        status = "failed"
    elif required_failures and not args.accept_partial:
        status = "failed"
    elif required_failures or optional_failures or nbn_failed \
            or missing_sources:
        status = "partial"
    else:
        status = "completed"

    report = {
        "at": datetime.now(timezone.utc).isoformat(),
        "data_dir": str(data_dir),
        "db": str(db_path),
        "bootstrap": True,
        "status": status,
        "accepted_partial": bool(args.accept_partial
                                 and status == "partial"),
        "empty_import_rejected": empty_import,
        "failed_required_sources": required_failures,
        "failed_optional_sources": optional_failures,
        "missing_sources": missing_sources,
        "download_failures": failed_downloads,
        "steps": [{k: s[k] for k in ("name", "returncode", "command",
                                     "stdout_tail", "stderr_tail")} for s in steps],
        "import_summary": import_summary,
        "expected_vs_imported": {
            "sources_attempted": len(attempted),
            "records_imported": import_summary.get("records_imported"),
        },
    }
    reports_dir = data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "last_import.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps({"status": report["status"], "data_dir": str(data_dir),
                      "db": str(db_path), "report": str(reports_dir / "last_import.json"),
                      "import_summary": import_summary,
                      "failed_required_sources": required_failures,
                      "failed_optional_sources": optional_failures,
                      "step_returncodes": {s["name"]: s["returncode"] for s in steps}}, indent=2))
    # 'partial' is a successful-but-incomplete provision: exit 0 so
    # automation can distinguish it from 'failed' (exit 1) while the
    # report preserves the partial status.
    return 0 if status in ("completed", "partial") else 1


def _read_json_file(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


if __name__ == "__main__":
    raise SystemExit(main())
