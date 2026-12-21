import asyncio
import json
import shutil

import pytest

from demo import make_demo
from fieldproof import cli, config, store, tools
from fieldproof.offline import OfflineModel


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")
    monkeypatch.setattr(make_demo, "ROOT", tmp_path / "projects")
    make_demo.make("flawed", True)
    make_demo.make("clean", False)


def run(project, **kw):
    kw.setdefault("decide", lambda m: {"decision": "approve", "reviewer": "test"})
    return asyncio.run(cli.audit(project, offline=True, **kw))


def rules_hit(run_id):
    return {f["rule"] for f in store.all_(run_id, "finding").values()}


def test_flawed_project_defects_are_found():
    out = run("flawed")
    assert out["decision"] == "approve"
    assert {"COV-MIN", "TIM-WINDOW", "TIM-VISITS", "MET-FIELDS", "INT-REF", "CLAIM"} <= rules_hit(out["run_id"])
    assert set(store.all_(out["run_id"], "action")) == set(store.all_(out["run_id"], "finding"))


def test_clean_project_has_no_findings():
    out = run("clean")
    assert store.all_(out["run_id"], "claim")
    assert store.all_(out["run_id"], "finding") == {}


def test_reviewer_loop_stops_and_marks_disputed():
    class Stubborn(OfflineModel):
        def answer(self, system, d):
            if "Try to break the verdict" in system:
                return {"accept": False, "question": "Why?"}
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
    verdicts = {v["verdict"] for v in store.all_(out["run_id"], "verdict").values()}
    assert "supported" not in verdicts


def test_reaudit_reports_resolved_findings():
    run("flawed")
    shutil.copy(config.PROJECTS / "clean" / "survey_tracks.geojson", config.PROJECTS / "flawed")
    out = run("flawed")
    text = open(out["report"]).read()
    assert "resolved: Only" in text


def test_no_decision_leaves_draft_and_bad_reply_rejects():
    assert run("clean", decide=None)["decision"] == "pending"
    assert run("clean", decide=lambda m: {"decision": "maybe"})["decision"] == "reject"


def test_path_escape_is_refused():
    with pytest.raises(Exception):
        run("../..")


def test_tools():
    class Ctx:
        state = {"run_id": run("flawed")["run_id"]}

    assert len(tools.query_observations("rhinolophus", Ctx())) == 1
    assert tools.search_project_text("horseshoe", Ctx())[0]["evidence_id"] == "DOC-p2"
    assert tools.next_survey_window("2026-12-21") == {"from": "2027-05-01", "to": "2027-09-30"}
    assert "unavailable" in tools.match_taxon("Pipistrellus")
