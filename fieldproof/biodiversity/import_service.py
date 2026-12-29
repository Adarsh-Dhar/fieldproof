"""Run the reference-data pipeline (normalize + SQLite import) as a job.

The pack scripts live in the data dir after seeding (or in the packaged
pack); they are invoked as subprocesses so the app's SQLite connections and
the scripts' own connections never interleave. Per-source normalizer
dispatch is handled inside normalize_sources.py via each manifest entry's
`normalizer` field (manual_request/manual_import sources produce a
manual_or_controlled_access status, never fake rows).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from . import db

PYTHON = sys.executable

# Large imports write normalized CSV/JSONL plus a SQLite DB beside the raw
# downloads — on a nearly-full disk they can take the volume down. Block
# the import when free space drops below this headroom.
MIN_FREE_BYTES = int(os.getenv(
    "FIELDPROOF_REFERENCE_MIN_FREE_MB", "2048")) * 1024 * 1024


def check_disk_headroom() -> None:
    """Raise RuntimeError when the reference data volume lacks space for
    an import. Never auto-delete raw sources or snapshots to make room."""
    usage = shutil.disk_usage(db.data_dir())
    if usage.free < MIN_FREE_BYTES:
        raise RuntimeError(
            f"insufficient disk space for reference import: "
            f"{usage.free / 1024**3:.1f} GiB free, "
            f"{MIN_FREE_BYTES / 1024**3:.1f} GiB required "
            f"(FIELDPROOF_REFERENCE_MIN_FREE_MB)")


def _script_path(name: str) -> Path:
    """Locate a pack script: prefer the data dir (operator-updatable copy),
    else the packaged pack. Scripts live at the pack root."""
    for candidate in (db.data_dir() / name, db.PACKAGED_PACK / name):
        if candidate.is_file():
            return candidate
    return db.PACKAGED_PACK / name


def _run_script(script: str, extra_args: list[str]) -> dict:
    data_dir = str(db.data_dir())
    env = dict(os.environ)
    env["FIELDPROOF_REFERENCE_DATA_DIR"] = data_dir
    env.setdefault("FIELDPROOF_REFERENCE_DB", str(db.db_path()))
    cmd = [PYTHON, str(_script_path(script)), "--data-dir", data_dir,
           *extra_args]
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env,
                          timeout=int(os.getenv(
                              "FIELDPROOF_REFERENCE_IMPORT_TIMEOUT", "7200")))
    return {"returncode": proc.returncode,
            "stdout_tail": proc.stdout[-4000:],
            "stderr_tail": proc.stderr[-4000:],
            "command": " ".join(cmd)}


def run_import(progress=None, normalize: bool = True) -> dict:
    """Normalize downloaded sources and import into the reference DB.

    `progress(stage, detail)` is an optional callback for job UIs.
    `normalize=False` reuses the existing normalized CSV/JSONL inputs and only
    rebuilds the SQLite DB — useful when refreshing reports or retrying an
    import without repeating a long normalization pass.
    Fails closed: a non-zero script exit raises RuntimeError and nothing is
    reported as imported.
    """
    db.seed_if_needed()
    data_dir = db.data_dir()
    check_disk_headroom()

    if normalize:
        if progress:
            progress("normalize", "running normalize_sources.py")
        norm = _run_script("normalize_sources.py", [])
        if norm["returncode"] != 0:
            raise RuntimeError(
                f"normalize_sources.py failed ({norm['returncode']}): "
                f"{norm['stderr_tail'] or norm['stdout_tail']}")
    else:
        norm = {"returncode": None, "status": "skipped_existing_normalized_inputs"}

    if progress:
        progress("import", "running import_into_sqlite.py")
    imp = _run_script("import_into_sqlite.py",
                      ["--replace", "--db", str(db.db_path())])
    if imp["returncode"] != 0:
        raise RuntimeError(
            f"import_into_sqlite.py failed ({imp['returncode']}): "
            f"{imp['stderr_tail'] or imp['stdout_tail']}")

    report = {"at": datetime.now(timezone.utc).isoformat(),
              "data_dir": str(data_dir), "db": str(db.db_path()),
              "normalize": {k: norm.get(k) for k in ("returncode", "status")},
              "import": {k: imp[k] for k in ("returncode",)}}
    summary_path = data_dir / "reports" / "import_summary.json"
    if summary_path.is_file():
        try:
            report["import_summary"] = json.loads(summary_path.read_text(encoding="utf-8"))
        except ValueError:
            report["import_summary"] = None
    else:
        try:
            report["import_summary"] = json.loads(imp["stdout_tail"].strip().splitlines()[-1]) \
                if imp["stdout_tail"].strip() else None
        except (ValueError, IndexError):
            # stdout_tail may be truncated; try parsing the whole tail as JSON
            try:
                report["import_summary"] = json.loads(imp["stdout_tail"])
            except ValueError:
                report["import_summary"] = None
    reports_dir = data_dir / "reports"
    reports_dir.mkdir(parents=True, exist_ok=True)
    (reports_dir / "last_import.json").write_text(json.dumps(report, indent=2))
    return report


def last_import_report() -> dict | None:
    path = db.data_dir() / "reports" / "last_import.json"
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
