import asyncio
import re

import pytest
from fastapi.testclient import TestClient

from fieldproof import api, checks, cli, config, geo_privacy, readiness, store, tools
from fieldproof.offline import OfflineModel
from fieldproof.surveys.registry import MODULES, module_for_meta
from fieldproof.surveys.rulebooks import load_rulebook
from fieldproof.workflow import _is_absolute_absence
from tests.surveys import packs


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")


def run(project, **kw):
    kw.setdefault("decide", lambda m: {"decision": "approve", "reviewer": "test",
                                       "acknowledge": True})
    return asyncio.run(cli.audit(project, offline=True, **kw))


def findings(out):
    return store.all_(out["run_id"], "finding").values()


def rules(out):
    return {f["rule"] for f in findings(out)}


def absence_verdicts(out):
    """Verdicts on the non-detection claim only."""
    run_id = out["run_id"]
    return [store.get(run_id, "verdict", cid)["verdict"]
            for cid, c in store.all_(run_id, "claim").items()
            if c["type"] == "absence"]


class Gullible(OfflineModel):
    def answer(self, system, d):
        out = super().answer(system, d)
        if "Judge ONE claim" in system:
            out["verdict"] = "supported"
        return out


@pytest.mark.parametrize("name", ["gcn", "reptile", "bird"])
def test_clean_pack_runs_end_to_end_without_bat_rules(name):
    out = run(packs.make(name))
    assert out["decision"] == "approve"
    assert store.all_(out["run_id"], "claim")
    assert not {r for r in rules(out) if r.startswith(("NBW-", "INT-", "GEO-"))}
    assert [f for f in findings(out)
            if f["status"] == "failed" and f["node"] != "claim"] == []
    assert "PROTOTYPE" in out["report"] or "PROTOTYPE" in open(out["report"]).read()


def test_every_emitted_rule_id_is_in_the_module_rulebook():
    out = run(packs.make("gcn", lab_results__csv=(
        "result_id,sample_id,analysis_date,reported_result\n"
        "R1,99,2026-05-01,maybe\n")))
    known = {r["id"] for r in load_rulebook("england.gcn_edna")["rules"]} | {"CLAIM"}
    assert rules(out) <= known


def test_missing_result_is_unknown_and_blocks_non_detection():
    out = run(packs.make("gcn", lab_results__csv=(
        "result_id,sample_id,analysis_date,reported_result\n")), model=Gullible())
    assert any(f["rule"] == "GCN-RESULT-COMPLETE" and f["status"] == "unknown"
               for f in findings(out))
    assert absence_verdicts(out) == ["not_supported"]


def test_positive_result_blocks_non_detection():
    out = run(packs.make("gcn", lab_results__csv=(
        "result_id,sample_id,analysis_date,reported_result\n"
        "R1,1,2026-05-20,positive\n")), model=Gullible())
    assert absence_verdicts(out) == ["not_supported"]


def test_unassessed_protocol_caps_a_clean_non_detection():
    assert absence_verdicts(run(packs.make("gcn"), model=Gullible())) == [
        "partly_supported"]


def test_reused_ids_across_record_kinds_stay_distinct():
    out = run(packs.make("gcn"))  # pond "1" and sample "1"
    ids = set(store.all_(out["run_id"], "pond")) | set(store.all_(out["run_id"], "sample"))
    assert len(ids) == 2


def test_broken_links_and_check_before_deployment():
    out = run(packs.make("reptile", refuge_checks__csv=(
        "check_id,refuge_id,visit_id,checked_at\n"
        "C1,F1,V1,2026-03-01\nC2,NOPE,V1,2026-05-10\n")))
    assert {"REP-CHECK-BEFORE-DEPLOY", "REP-LINK"} <= rules(out)


@pytest.mark.parametrize("module_id,absolute,observed", [
    ("england.gcn_edna", "There are no great crested newts on the site.",
     "No great crested newts were detected during sampling."),
    ("england.reptile_presence_absence", "The site has no reptiles.",
     "No reptiles were recorded during the visits."),
    ("england.breeding_bird_site_survey", "There are no breeding birds here.",
     "No breeding birds were observed during the visits."),
])
def test_absolute_absence_guard_per_module(module_id, absolute, observed):
    module = MODULES[module_id]
    assert _is_absolute_absence({"quote": absolute}, module)
    assert not _is_absolute_absence({"quote": observed}, module)


def test_reaudit_closing_tests_run_the_modules_own_checks(monkeypatch):
    bad = "result_id,sample_id,analysis_date,reported_result\nR1,99,2026-05-20,negative\n"
    run(packs.make("gcn", lab_results__csv=bad))

    def bat_check(run_id):
        raise AssertionError("NBW check executed for a GCN run")
    for name in list(checks.CHECKS):
        monkeypatch.setitem(checks.CHECKS, name, bat_check)
    (config.PROJECTS / "gcn" / "lab_results.csv").write_text(bad.replace(",99,", ",1,"))
    out = run("gcn")
    closing = store.all_(out["run_id"], "close_test").values()
    assert any(c["result"] == "passed" for c in closing)  # a re-check really ran
    assert "NBW check executed" not in str(list(closing))


def test_get_rule_is_run_specific():
    class Ctx:
        state = {"run_id": "r1"}
    store.put("r1", "meta", "project", {"survey_module_id": "england.gcn_edna"})
    assert tools.get_rule("GCN-LINK", Ctx())["title"]
    assert "error" in tools.get_rule("NBW-WALK-START", Ctx())


def test_readiness_uses_module_files():
    good = readiness.inspect_project(packs.make("gcn"))
    assert good["status"] == "ready_with_warnings"
    bad = readiness.inspect_project(packs.make("reptile", refuges__csv=None))
    assert bad["status"] == "blocked"
    assert not any("observations.csv" == c.get("file") for c in bad["checks"])


def test_grid_references_are_masked():
    assert geo_privacy.redact({"grid_reference": "SP 12345 67890"}) == {
        "grid_reference": "[redacted]"}


def test_legacy_and_unknown_project_metadata():
    assert module_for_meta({"survey_type": "NBW"}).id == "england.nbw"
    assert module_for_meta({}).id == "england.nbw"
    with pytest.raises(ValueError):
        module_for_meta({"survey_type": "DRAGONS"})


def test_api_gates_prototypes_and_locks_the_module(monkeypatch):
    monkeypatch.delenv("FIELDPROOF_EXPERIMENTAL_MODULES", raising=False)
    client = TestClient(api.app)
    body = {"name": "p1", "lat": 52, "lon": -1.5,
            "survey_module_id": "england.gcn_edna"}
    assert client.post("/projects", json=body).status_code == 422
    monkeypatch.setenv("FIELDPROOF_EXPERIMENTAL_MODULES", "1")
    assert client.post("/projects", json=body).status_code == 200
    assert len(client.get("/survey-modules").json()) == 4
    # A client that omits the module must not silently reset it to NBW.
    plain = {"name": "p1", "lat": 52, "lon": -1.5}
    assert client.put("/projects/p1", json=plain).json()[
        "survey_module_id"] == "england.gcn_edna"
    switch = {**plain, "survey_module_id": "england.nbw"}
    assert client.put("/projects/p1", json=switch).status_code == 409
    assert client.get("/methodology", params={
        "module_id": "england.gcn_edna"}).json()["survey_type"] == "GCN pond eDNA"
