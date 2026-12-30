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


NEW_PACKS = ["badger", "dormouse", "otter", "vole", "butterfly",
             "pollinator", "fish", "macro"]


@pytest.mark.parametrize("name", ["gcn", "reptile", "bird"] + NEW_PACKS)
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
    ("england.badger_sett_survey", "There are no badgers on the site.",
     "No badger signs were recorded during the checks."),
    ("england.dormouse_nest_tube", "There are no dormice in the wood.",
     "No dormice were recorded during the tube checks."),
    ("england.otter_survey", "There are no otters along the watercourse.",
     "No otter signs were recorded during the visits."),
    ("england.water_vole_survey", "There are no water voles on the reach.",
     "No water vole signs were recorded during the survey."),
    ("england.butterfly_transect", "There are no butterflies in the meadow.",
     "No butterflies were recorded during the transect."),
    ("england.pollinator_survey", "There are no pollinators in the habitat.",
     "No pollinators were recorded during the survey."),
    ("england.freshwater_fish_survey", "There are no fish in the pond.",
     "No fish were recorded during the survey."),
    ("england.macroinvertebrate_survey",
     "There are no macroinvertebrates in the stream.",
     "No macroinvertebrates were recorded in the samples."),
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
    assert len(client.get("/survey-modules").json()) == len(MODULES)
    # A client that omits the module must not silently reset it to NBW.
    plain = {"name": "p1", "lat": 52, "lon": -1.5}
    assert client.put("/projects/p1", json=plain).json()[
        "survey_module_id"] == "england.gcn_edna"
    switch = {**plain, "survey_module_id": "england.nbw"}
    assert client.put("/projects/p1", json=switch).status_code == 409
    assert client.get("/methodology", params={
        "module_id": "england.gcn_edna"}).json()["survey_type"] == "GCN pond eDNA"


@pytest.mark.parametrize("name", NEW_PACKS)
def test_emitted_rules_are_in_the_module_rulebook(name):
    out = run(packs.make(name))
    module_id = store.get(out["run_id"], "meta", "project")[
        "survey_module_id"]
    known = {r["id"] for r in load_rulebook(module_id)["rules"]} | {"CLAIM"}
    assert rules(out) <= known


@pytest.mark.parametrize("name", NEW_PACKS)
def test_no_other_modules_rules_leak(name):
    """Cross-module contamination: only this module's prefixes may appear."""
    out = run(packs.make(name))
    module_id = store.get(out["run_id"], "meta", "project")[
        "survey_module_id"]
    own_prefixes = {r["id"].split("-")[0] for r in
                    load_rulebook(module_id)["rules"]}
    foreign = {r for r in rules(out)
               if "-" in r and r.split("-")[0] not in own_prefixes
               and not r.startswith(("COMMON", "CLAIM", "INT", "GEO",
                                     "NBW"))}
    assert not foreign, f"{name}: foreign rule ids {foreign}"


# ---- negative / contradictory / incomplete cases per module ----------

def test_badger_check_before_sett_established_and_bad_link():
    out = run(packs.make("badger", sett_checks__csv=(
        "check_id,sett_id,visit_id,checked_at,observer,sign_type\n"
        "C1,S1,V1,2025-12-01,A Person,spoil heap\n"
        "C2,NOPE,V1,2026-05-10,A Person,latrine\n")))
    assert {"BDG-CHRONOLOGY", "BDG-LINK"} <= rules(out)


def test_dormouse_check_before_install_and_unknown_taxon():
    out = run(packs.make("dormouse", tube_checks__csv=(
        "check_id,box_id,visit_id,checked_at,observer,result,species\n"
        "C1,B1,V1,2026-03-01,A Person,occupied,Mus musculus\n")))
    assert {"DOR-CHRONOLOGY", "DOR-TAXON"} <= rules(out)


def test_otter_sign_link_and_nonbinomial_taxon():
    out = run(packs.make("otter", field_signs__csv=(
        "sign_id,reach_id,visit_id,observed_at,observer,sign_type,species\n"
        "G1,NOPE,V1,2026-05-10,A Person,spraint,otter\n")))
    assert {"OTT-LINK", "OTT-TAXON"} <= rules(out)


def test_vole_observation_outside_reach_coverage():
    out = run(packs.make("vole", vole_observations__csv=(
        "observation_id,reach_id,visit_id,observed_at,observer,sign_type\n"
        "O1,R9,V1,2026-05-10,A Person,latrine\n")))
    assert "WVO-LINK" in rules(out)


def test_butterfly_bad_count_and_duplicate():
    out = run(packs.make("butterfly", butterfly_counts__csv=(
        "count_id,visit_id,species,count,datetime,count_type,observer,method\n"
        "T1,V1,Maniola jurtina,many,2026-05-10T10:00,individuals,A Person,transect\n"
        "T2,V1,Maniola jurtina,3,2026-05-10T10:00,individuals,A Person,transect\n")))
    # T1 count is non-numeric -> failed; T2 alone can't duplicate T1's key.
    assert "BFT-COUNT" in rules(out)


def test_pollinator_nonbinomial_species_review():
    out = run(packs.make("pollinator", pollinator_observations__csv=(
        "observation_id,visit_id,species,count,datetime,count_type,substrate,observer\n"
        "P1,V1,honey bee,5,2026-05-10T11:00,individuals,Crataegus,A Person\n")))
    assert "POL-TAXON" in rules(out)


def test_fish_sample_before_waterbody_and_missing_method():
    out = run(packs.make("fish", fish_records__csv=(
        "record_id,waterbody_id,visit_id,sampled_at,observer,method,species,count\n"
        "F1,W9,V1,2026-05-10,A Person,,Salmo trutta,2\n")))
    assert {"FISH-LINK", "FISH-RECORD-DOC"} <= rules(out)


def test_macro_identification_before_sampling_and_bad_link():
    out = run(packs.make("macro", identifications__csv=(
        "record_id,sample_id,taxon,count,analysed_at,analyst,reference\n"
        "I1,S9,Baetis rhodani,3,2026-04-01,A Analyst,LAB-1\n")))
    assert "MAC-LINK" in rules(out)


def test_macro_identification_predates_sample():
    out = run(packs.make("macro", identifications__csv=(
        "record_id,sample_id,taxon,count,analysed_at,analyst,reference\n"
        "I1,S1,Baetis rhodani,3,2026-05-01,A Analyst,LAB-1\n")))
    assert "MAC-CHRONOLOGY" in rules(out)


def test_incomplete_pack_blocks_module_audit(name="badger"):
    """A required table with no data rows must surface as unknown, not pass."""
    out = run(packs.make(name, sett_checks__csv=(
        "check_id,sett_id,visit_id,checked_at,observer,sign_type\n")))
    assert any(f["rule"] == "BDG-EVIDENCE-PRESENT" and f["status"] == "unknown"
               for f in findings(out))


def test_module_template_endpoint_lists_headers(monkeypatch):
    monkeypatch.setenv("FIELDPROOF_EXPERIMENTAL_MODULES", "1")
    client = TestClient(api.app)
    tpl = client.get("/survey-modules/england.badger_sett_survey/template")
    assert tpl.status_code == 200
    body = tpl.json()
    names = {t["filename"] for t in body["tables"]}
    assert {"setts.csv", "survey_visits.csv", "sett_checks.csv"} <= names
    sett = next(t for t in body["tables"] if t["filename"] == "setts.csv")
    assert "sett_id" in sett["headers"] and "established_at" in sett["headers"]
    assert client.get("/survey-modules/nope/template").status_code == 404
