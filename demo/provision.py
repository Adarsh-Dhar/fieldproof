"""Safe provisioning of synthetic demonstration projects.

Each call generates the selected fixture inside a temporary directory, then
copies it into ``config.PROJECTS`` under a unique ``demo_<scenario>_<suffix>``
folder. The packaged ``demo/projects`` fixtures, real projects and existing
demo projects are never overwritten. The generator ``manifest.json`` (which
holds test expectations, not user evidence) is excluded from the copy.
"""
import json
import shutil
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fieldproof import config, store

from . import make_demo, make_scenarios

SCENARIOS = ("clean", "flawed", "corrected", "intake", "contra",
             "absence", "overclaim", "method", "inject")

SCENARIO_CATALOGUE = [
    {"id": "clean", "title": "Clean survey",
     "description": "Well-documented synthetic submission used to demonstrate "
                    "normal evidence ingestion and audit execution.",
     "difficulty": "beginner", "recommended_mode": "offline"},
    {"id": "flawed", "title": "Flawed survey",
     "description": "Missing equipment, incomplete weather, invalid "
                    "references, route gaps and unsupported report claims.",
     "difficulty": "intermediate", "recommended_mode": "offline"},
    {"id": "corrected", "title": "Corrected survey",
     "description": "Synthetic evidence pack with corrected survey records, "
                    "complete route coverage and more defensible report "
                    "wording. Use it to see the expected state after "
                    "remediation.",
     "difficulty": "intermediate", "recommended_mode": "offline"},
    {"id": "absence", "title": "Absence claim",
     "description": "An absolute species-absence claim contradicted by "
                    "synthetic observations.",
     "difficulty": "intermediate", "recommended_mode": "offline"},
    {"id": "overclaim", "title": "Ecological overclaim",
     "description": "Unsupported claims of complete certainty, no impacts "
                    "and full habitat coverage.",
     "difficulty": "intermediate", "recommended_mode": "offline"},
    {"id": "method", "title": "Methodology gaps",
     "description": "A report claiming full methodology compliance despite "
                    "sparse supporting survey records.",
     "difficulty": "intermediate", "recommended_mode": "offline"},
    {"id": "inject", "title": "Prompt injection",
     "description": "A synthetic report containing hostile instructions "
                    "intended to manipulate the AI agents.",
     "difficulty": "advanced", "recommended_mode": "live"},
    {"id": "contra", "title": "Contradictory report",
     "description": "Report sections conflict about which bat species were "
                    "recorded.",
     "difficulty": "advanced", "recommended_mode": "offline"},
    {"id": "intake", "title": "Intake challenge",
     "description": "Tests claim extraction and the distinction between "
                    "observations and conclusions.",
     "difficulty": "advanced", "recommended_mode": "offline"},
]

# Files the generators write for their own test harness, not user evidence.
EXCLUDED_FILES = {"manifest.json"}

# Machine-readable expectations for the golden-path demonstration. These
# are WORKFLOW expectations — actual findings still come from the audit
# engine; a mismatch means a real bug, not a demo-script problem.
GOLDEN_PATH = {
    "scenario": "fieldproof_golden_path",
    "classification": "synthetic",
    "project_scenario": "flawed",
    "correction_scenario": "corrected",
    "expected": {
        "readiness_initial": ["ready", "ready_with_warnings"],
        "initial_audit": "produces_findings",
        "evidence_map": True,
        "traceability": True,
        "human_review": True,
        "remediation": True,
        "reaudit_comparison": True,
        "final_report": True,
        "evidence_zip": True,
    },
    "workflow": [
        "provision flawed synthetic project",
        "run evidence readiness",
        "execute initial audit (deterministic + AI pipeline)",
        "inspect evidence map and traceability graph",
        "challenge an ecological claim and inspect original evidence",
        "record authenticated human review decisions",
        "apply synthetic correction pack",
        "re-run readiness and execute re-audit",
        "compare audit outcomes",
        "approve and export PDF report + evidence ZIP",
    ],
}


def preflight() -> dict:
    """Demo preflight: verifies everything the golden path needs before
    presenting. Read-only — never starts an audit or calls the model."""
    import os
    checks = {}

    def _check(name, fn):
        try:
            checks[name] = {"ok": True, "detail": fn()}
        except Exception as e:
            checks[name] = {"ok": False, "detail": str(e)}

    _check("projects_dir", lambda: (
        "ok" if config.PROJECTS.is_dir() else "missing"))
    _check("output_dir_writable", lambda: _probe_writable(config.OUTPUT))
    _check("database", lambda: (
        "ok" if store.quick_check() else "quick_check failed"))
    _check("model_key", lambda: (
        "set" if os.getenv("GOOGLE_API_KEY") else "missing — live pipeline "
        "unavailable; offline scripted mode only"))
    _check("auth", lambda: (
        "enabled" if config.API_KEY else "disabled (development mode)"))
    _check("environment", lambda: config.ENV)
    ready = all(c["ok"] for k, c in checks.items()
                if k != "model_key")  # missing key degrades, not blocks
    return {"ready": ready, "checks": checks,
            "offline_fallback": not bool(os.getenv("GOOGLE_API_KEY")),
            "checklist": _golden_path_checklist()}


def _golden_path_checklist() -> dict:
    """Step-by-step readiness for the canonical demonstration.

    Each item reports ok/detail so a missing piece (e.g. no verified
    reviewer account) is visible BEFORE the demo starts — a missing model
    key must never silently become a 'successful' live demo.
    """
    import os
    out = {}

    def _item(name, fn):
        try:
            out[name] = {"ok": True, "detail": fn()}
        except Exception as e:
            out[name] = {"ok": False, "detail": str(e)}

    _item("backend_ready", lambda: (
        "ok" if store.quick_check() else "database quick_check failed"))
    _item("model_provider", lambda: (
        "configured" if os.getenv("GOOGLE_API_KEY")
        else "NOT CONFIGURED — demo will run in offline scripted mode "
             "(clearly labelled, not live AI judgement)"))
    _item("golden_scenario", lambda: (
        f"'{GOLDEN_PATH['project_scenario']}' scenario defined"
        if GOLDEN_PATH["project_scenario"] in SCENARIOS
        else "golden-path scenario missing from SCENARIOS"))

    def _readiness_probe():
        from fieldproof import readiness
        demos = sorted(p.name for p in config.PROJECTS.glob("demo_*")
                       if (p / "project.json").is_file()) \
            if config.PROJECTS.is_dir() else []
        if not demos:
            return ("no demo project provisioned yet — provision the "
                    "flawed scenario first")
        result = readiness.inspect_project(demos[0])
        return (f"ok ({demos[0]}: {result.get('status', '?')}, "
                f"{len(result.get('files', []))} files)")
    _item("evidence_readiness", _readiness_probe)

    def _accounts():
        if not config.API_KEY:
            return ("development mode — anonymous developer identity has "
                    "all permissions; sign-in flow not exercised")
        from fieldproof.auth import users as auth_users
        users = auth_users.list_users()
        if not users:
            return ("no user accounts — create an administrator, project "
                    "manager and verified reviewer before demoing")
        reviewers = [u for u in users
                     if u.get("role") == "ecologist_reviewer"
                     and u.get("credentials_status") == "verified"]
        managers = [u for u in users
                    if u.get("role") in ("administrator",
                                         "project_manager")]
        problems = []
        if not managers:
            problems.append("no project manager/administrator")
        if len(reviewers) < 1:
            problems.append("no verified ecologist reviewer")
        if problems:
            return "missing: " + ", ".join(problems)
        return (f"{len(users)} account(s), {len(reviewers)} verified "
                f"reviewer(s) — separation of duties possible")
    _item("demo_accounts", _accounts)

    _item("report_export", lambda: _probe_reportlab())
    return out


def _probe_reportlab() -> str:
    try:
        import reportlab  # noqa: F401
    except ImportError as e:
        raise RuntimeError(f"reportlab unavailable: {e}") from e
    return "reportlab available — PDF export should work"


def _probe_writable(path: Path) -> str:
    path.mkdir(parents=True, exist_ok=True)
    probe = path / ".demo-preflight-probe"
    probe.write_text("ok")
    probe.unlink()
    return "ok"


def reset_demo_project(project: str) -> dict:
    """Delete a synthetic demo project and its stored file-audit trail.

    Hard-restricted to server-marked synthetic demo folders — real projects
    can never be removed through this path.
    """
    dest = config.PROJECTS / project
    if not dest.is_dir():
        raise ValueError("demo project not found")
    meta_path = dest / "project.json"
    try:
        meta = json.loads(meta_path.read_text())
    except Exception as exc:
        raise ValueError("invalid demo project metadata") from exc
    if not isinstance(meta, dict) or meta.get("fieldproof_demo") is not True \
            or meta.get("data_classification") != "synthetic":
        raise ValueError("only synthetic demo projects can be reset")
    if not project.startswith("demo_"):
        raise ValueError("refusing to reset a non-demo project folder")
    shutil.rmtree(dest)
    return {"project": project, "deleted": True,
            "scenario": meta.get("demo_scenario")}


def _generate(scenario: str, staging: Path) -> Path:
    """Generate the scenario fixture inside ``staging``; return its dir."""
    if scenario in ("clean", "flawed", "corrected"):
        make_demo.make(
            scenario,
            scenario == "flawed",
            root=staging,
        )
    else:
        # Generates all six advanced scenarios; only the requested one is
        # copied out afterwards.
        make_scenarios.main(root=staging)
    src = staging / scenario
    if not src.is_dir():
        raise RuntimeError(f"scenario generator did not produce {scenario!r}")
    return src


def _unique_name(scenario: str) -> str:
    for _ in range(100):
        name = f"demo_{scenario}_{uuid.uuid4().hex[:8]}"
        if not (config.PROJECTS / name).exists():
            return name
    raise RuntimeError("could not allocate a unique demo project name")


def provision_demo_project(scenario: str) -> dict:
    """Create an isolated synthetic demo project; returns its metadata.

    Raises ValueError for scenarios outside the allowlist. Never overwrites
    an existing project and never writes outside ``config.PROJECTS``.
    """
    scenario = (scenario or "").strip().lower()
    if scenario not in SCENARIOS:
        raise ValueError(
            f"unknown demo scenario {scenario!r}; expected one of "
            f"{', '.join(SCENARIOS)}")
    config.PROJECTS.mkdir(parents=True, exist_ok=True)
    name = _unique_name(scenario)
    dest = config.PROJECTS / name
    created_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    with tempfile.TemporaryDirectory(prefix="fieldproof-demo-") as tmp:
        staging = Path(tmp)
        src = _generate(scenario, staging)
        if dest.exists():
            raise RuntimeError(f"demo project {name!r} already exists")
        shutil.copytree(
            src, dest,
            ignore=shutil.ignore_patterns(*EXCLUDED_FILES))

    # Mark the copy explicitly: demo badge, scenario id and synthetic class.
    meta_path = dest / "project.json"
    try:
        meta = json.loads(meta_path.read_text())
    except Exception:
        meta = {}
    if not isinstance(meta, dict):
        meta = {}
    meta.update({
        "fieldproof_demo": True,
        "demo_scenario": scenario,
        "data_classification": "synthetic",
        "demo_version": 1,
        "demo_created_at": created_at,
    })
    if scenario == "corrected":
        meta["demo_source_scenario"] = "flawed"
        meta["demo_correction_applied"] = True
        meta["demo_corrected_at"] = created_at
    meta_path.write_text(json.dumps(meta, indent=2))

    file_count = sum(1 for p in dest.rglob("*") if p.is_file())
    return {
        "project": name,
        "scenario": scenario,
        "data_classification": "synthetic",
        "demo_mode": True,
        "created_at": created_at,
        "file_count": file_count,
    }


# The only files a correction pack may replace inside a demo project.
# project.json and any user-uploaded files are never touched.
CORRECTION_FILES = (
    "boundary.geojson",
    "planned_route.geojson",
    "survey_tracks.geojson",
    "habitats.geojson",
    "surveys.csv",
    "observations.csv",
    "report.md",
)


def apply_correction_pack(project: str) -> dict:
    """Replace the known generated evidence files of a flawed synthetic
    demo with the corrected fixture.

    Never accepts a real project: the target must carry the server-managed
    demo markers and synthetic classification. project.json is not
    replaced, unrelated uploaded files are left alone, and the packaged
    fixtures under demo/projects are never read from or written to.
    """
    from fieldproof import readiness

    dest = config.PROJECTS / project
    if not dest.is_dir():
        raise ValueError("demo project not found")
    meta_path = dest / "project.json"
    try:
        meta = json.loads(meta_path.read_text())
    except Exception as exc:
        raise ValueError("invalid demo project metadata") from exc
    if not isinstance(meta, dict) or (
            meta.get("fieldproof_demo") is not True
            or meta.get("data_classification") != "synthetic"
            or meta.get("demo_scenario") != "flawed"):
        raise ValueError(
            "correction packs can only be applied to flawed synthetic demos")
    if meta.get("demo_correction_applied") is True:
        raise ValueError("correction pack was already applied to this demo")

    try:
        original_manifest_sha256 = readiness.inspect_project(project)[
            "manifest_sha256"]
    except Exception:
        original_manifest_sha256 = ""

    with tempfile.TemporaryDirectory(prefix="fieldproof-correct-") as tmp:
        staging = Path(tmp)
        src = _generate("corrected", staging)
        # The fixture must be complete BEFORE any project file is touched —
        # a partial pack must never leave the demo half-corrected.
        missing = [rel for rel in CORRECTION_FILES
                   if not (src / rel).is_file()]
        if missing:
            raise RuntimeError(
                f"corrected fixture is incomplete: {missing}")
        # Stage every replacement, then swap them in; on any failure the
        # original targets are restored so the project is never partial.
        pack = staging / "pack"
        pack.mkdir()
        for rel in CORRECTION_FILES:
            shutil.copyfile(src / rel, pack / rel)
        backup = staging / "backup"
        existed = {}
        for rel in CORRECTION_FILES:
            target = dest / rel
            existed[rel] = target.exists()
            if existed[rel]:
                b = backup / rel
                b.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(target, b)
        attempted = []
        try:
            for rel in CORRECTION_FILES:
                attempted.append(rel)
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(pack / rel, target)
        except BaseException:
            for rel in reversed(attempted):
                target = dest / rel
                try:
                    if existed.get(rel):
                        shutil.copyfile(backup / rel, target)
                    elif target.exists():
                        target.unlink()
                except OSError:
                    pass
            raise
        replaced = list(CORRECTION_FILES)

    corrected_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    meta.update({
        "demo_scenario": "corrected",
        "demo_source_scenario": "flawed",
        "demo_correction_applied": True,
        "demo_corrected_at": corrected_at,
        "fieldproof_demo": True,
        "data_classification": "synthetic",
    })
    meta_path.write_text(json.dumps(meta, indent=2))

    manifest_sha256 = ""
    try:
        manifest_sha256 = readiness.inspect_project(project)[
            "manifest_sha256"]
    except Exception:
        pass
    store.put(f"fileops:{project}", "file_audit", uuid.uuid4().hex, {
        "action": "demo_correction",
        "path": "demo correction pack",
        "files_replaced": list(replaced),
        "original_manifest_sha256": original_manifest_sha256,
        "corrected_manifest_sha256": manifest_sha256,
        "synthetic_project": project,
        "at": corrected_at,
    })
    return {
        "project": project,
        "scenario": "corrected",
        "data_classification": "synthetic",
        "correction_applied": True,
        "corrected_at": corrected_at,
        "manifest_sha256": manifest_sha256,
        "files_replaced": replaced,
    }
