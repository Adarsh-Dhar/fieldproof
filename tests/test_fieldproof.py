import asyncio
import json
import shutil
from datetime import date

import pytest

from demo import make_demo
from fieldproof import checks, cli, config, ingest, store, tools
from fieldproof.offline import OfflineModel


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(make_demo, "ROOT", tmp_path / "projects")
    make_demo.make("flawed", True)
    make_demo.make("clean", False)


def run(project, **kw):
    kw.setdefault("decide", lambda m: {"decision": "approve", "reviewer": "test",
                                       "acknowledge": True})
    return asyncio.run(cli.audit(project, offline=True, **kw))


def rules_hit(run_id):
    return {f["rule"] for f in store.all_(run_id, "finding").values()}


def test_flawed_project_defects_are_found():
    out = run("flawed")
    assert out["decision"] == "approve"
    assert {"NBW-WALK-START", "NBW-DEVIATION-JUSTIFIED", "NBW-DOC-EQUIPMENT",
            "NBW-WEATHER-RECORDED", "GEO-ROUTE-DISCREPANCY", "INT-REF"} <= rules_hit(out["run_id"])
    assert set(store.all_(out["run_id"], "action")) == set(store.all_(out["run_id"], "finding"))


def test_offline_run_persists_execution_observability_events():
    created = []
    out = run("flawed", on_run_created=created.append)
    events = list(store.all_(out["run_id"], "execution_event").values())
    assert created == [out["run_id"]]
    assert events
    event_types = {event["event_type"] for event in events}
    assert {"workflow_started", "stage_started", "stage_completed",
            "agent_started", "agent_attempt_started", "agent_completed",
            "handoff", "claim_assessed", "human_approval_requested",
            "human_approval_recorded", "workflow_completed"} <= event_types
    assert all("quote" not in event for event in events)
    assert all("coordinates" not in event for event in events)


def test_clean_project_has_no_findings():
    out = run("clean")
    assert store.all_(out["run_id"], "claim")
    assert store.all_(out["run_id"], "finding") == {}
    assert all(v["verdict"] == "supported" for v in store.all_(out["run_id"], "verdict").values())


def test_reviewer_loop_stops_and_marks_disputed():
    class Stubborn(OfflineModel):
        def answer(self, system, d):
            if "Try to break the verdict" in system:
                return {"accept": False, "question": "Why?",
                        "evidence_ids": [], "challenge_reason": "unsupported_claim"}
            return super().answer(system, d)

    out = run("clean", model=Stubborn())
    assert all(v["disputed"] for v in store.all_(out["run_id"], "verdict").values())
    assert len(store.all_(out["run_id"], "challenge")) == 2 * len(store.all_(out["run_id"], "claim"))


def test_model_cannot_pass_an_absence_claim_or_invent_evidence():
    class Gullible(OfflineModel):
        def answer(self, system, d):
            out = super().answer(system, d)
            if "Judge ONE claim" in system:
                out.update(verdict="supported",
                           evidence_for=[] if d["claim"]["type"] == "absence" else ["OBS-404"])
            return out

    out = run("flawed", model=Gullible())
    verdicts = store.all_(out["run_id"], "verdict")
    for c, v in verdicts.items():
        if v["verdict"] == "supported":
            assert v["evidence_for"], f"{c} supported with no evidence"
    claims = store.all_(out["run_id"], "claim")
    for c, v in verdicts.items():
        if claims[c]["type"] in ("absence", "species_absence"):
            assert v["verdict"] != "supported"


def test_absolute_absence_can_never_be_supported():
    class Pushy(OfflineModel):
        def answer(self, system, d):
            out = super().answer(system, d)
            if "Judge ONE claim" in system and d["claim"]["type"] == "species_absence":
                out.update(verdict="supported", evidence_for=["DOC-p1"])
            return out

    out = run("flawed", model=Pushy())
    claims = store.all_(out["run_id"], "claim")
    verdicts = store.all_(out["run_id"], "verdict")
    for c, cl in claims.items():
        if cl["type"] == "species_absence":
            assert verdicts[c]["verdict"] == "cannot_assess"


def test_sunset_and_timezone():
    # London sunset on a known summer date, BST-aware
    s = checks.sunset(date(2026, 6, 21), 51.5, -0.1)
    assert s.tzinfo is not None and s.utcoffset().total_seconds() == 3600  # BST
    assert s.hour == 21 and 15 <= s.minute <= 30  # ~21:21 BST
    # same date in winter is GMT
    w = checks.sunset(date(2026, 1, 15), 51.5, -0.1)
    assert w.utcoffset().total_seconds() == 0
    # walk-start rule: 30 min after sunset is compliant, 10 min is not
    meta = {"lat": 52.0, "lon": -1.5}
    store.put("t", "meta", "project", meta)
    sun = checks.sunset(date(2026, 4, 22), 52.0, -1.5)
    early = (sun + __import__("datetime").timedelta(minutes=10)).strftime("%H:%M")
    ok = (sun + __import__("datetime").timedelta(minutes=45)).strftime("%H:%M")
    base = dict(id="SV-1", survey_date="2026-04-22", timezone="Europe/London",
                arrival_time="18:00", stationary_observation_start="19:00",
                stationary_observation_end="20:00", walk_end="23:00",
                method="nbw", equipment="detector", surveyor="ecologist",
                weather_start_temp_c="12", weather_start_wind_ms="2",
                weather_start_rain_mm="0", weather_end_temp_c="11",
                weather_end_wind_ms="2", weather_end_rain_mm="0",
                weather_notes="", route_notes="", acoustic_notes="", deviation_notes="")
    store.put("t", "survey", "SV-1", {**base, "walk_start": early})
    rules = {f["rule"]: f for f in checks.timing("t")}
    assert rules["NBW-WALK-START"]["status"] == "failed"
    store.put("t", "survey", "SV-1", {**base, "walk_start": ok})
    rules = {f["rule"]: f for f in checks.timing("t")}
    assert "NBW-WALK-START" not in rules


def test_ingest_provenance_and_namespaces():
    rid = run("flawed")["run_id"]
    obs = store.all_(rid, "observation")
    assert all(o["file_sha256"] and o["source_row"] for o in obs.values())
    meta = store.get(rid, "meta", "project")
    assert all(len(v["sha256"]) == 64 for v in meta["files"].values())
    assert len(meta["evidence_manifest_sha256"]) == 64
    manifest = store.get(rid, "meta", "evidence_manifest")
    assert manifest["files"] == meta["files"]
    runtime = store.get(rid, "meta", "runtime")
    assert runtime["mode"] == "offline"
    assert runtime["backend"]["version"]
    assert runtime["backend"]["build_sha"]
    # report page evidence resolves through lookup
    assert store.lookup(rid, "DOC-p1")["kind"] == "page"


def test_reaudit_reports_resolved_findings():
    run("flawed")
    shutil.copy(config.PROJECTS / "clean" / "survey_tracks.geojson",
                config.PROJECTS / "flawed")
    out = run("flawed")
    text = open(out["report"]).read()
    assert "Resolved" in text


def test_no_decision_leaves_draft_and_bad_reply_rejects():
    assert run("clean", decide=None)["decision"] == "pending"
    assert run("clean", decide=lambda m: {"decision": "maybe"})["decision"] == "reject"
    # approve without reviewer name or acknowledgement is refused
    assert run("clean", decide=lambda m: {"decision": "approve"})["decision"] == "reject"
    assert run("clean", decide=lambda m: {"decision": "approve", "reviewer": "x"})[
        "decision"] == "reject"


def test_path_escape_is_refused():
    with pytest.raises(Exception):
        run("../..")


def test_tools():
    class Ctx:
        state = {"run_id": run("flawed")["run_id"]}

    assert len(tools.query_observations("rhinolophus", Ctx())) == 1
    assert tools.search_project_text("horseshoe", Ctx())[0]["evidence_id"] == "DOC-p2"
    # Disabled until an ecologist-verified seasonal rulebook exists
    assert "unavailable" in tools.next_survey_window("2026-12-21")
    assert "unavailable" in tools.match_taxon("Pipistrellus")


def test_dynamic_node_error_is_unwrapped_for_retry_classification():
    """ADK wraps agent failures in DynamicNodeFailError('Dynamic node X
    failed'), which hides transient errors like Gemini 503s from the retry
    classifier in ask(). The real cause must be recovered."""
    from google.adk.workflow._errors import DynamicNodeFailError
    from fieldproof import workflow

    inner = Exception("503 UNAVAILABLE. {'error': {'code': 503, 'message': "
                    "'This model is currently experiencing high demand'}}")
    wrapped = DynamicNodeFailError(message="Dynamic node intake failed",
                                   error=inner, error_node_path="wf/intake")
    # The wrapper text alone must NOT look retryable — that was the bug.
    assert not any(k in str(wrapped).lower() for k in workflow.RETRYABLE)
    cause = workflow._unwrap_agent_error(wrapped)
    assert cause is inner
    low = str(cause).lower()
    assert any(k in low for k in workflow.RETRYABLE)
    assert not any(k in low for k in workflow.FATAL)
    # Nested wrappers and non-wrapped errors behave too.
    nested = DynamicNodeFailError(message="outer", error=wrapped,
                                  error_node_path="wf/outer")
    assert workflow._unwrap_agent_error(nested) is inner
    assert workflow._unwrap_agent_error(inner) is inner


def test_compound_non_detection_plus_absolute_absence_is_capped():
    from fieldproof.workflow import _is_absolute_absence
    claims = [
        {"type": "other", "quote": "No bats were detected during the visit; the site is completely devoid of bat activity."},
        {"type": "other", "quote": "No bats were recorded. The site contains no bats."},
        {"type": "other", "quote": "The site is entirely devoid of chiroptera."},
    ]
    assert all(_is_absolute_absence(claim) for claim in claims)


def test_observed_non_detection_alone_is_not_absolute_absence():
    from fieldproof.workflow import _is_absolute_absence
    claims = [
        {"type": "other", "quote": "No bats were recorded during the surveys."},
        {"type": "other", "quote": "No bat activity was detected on this visit."},
    ]
    assert not any(_is_absolute_absence(claim) for claim in claims)
