"""Taxonomy resolver and evaluation-variant packs."""
import asyncio

import pytest

from fieldproof import cli, config, store
from fieldproof.surveys import taxonomy
from tests.surveys import packs


@pytest.fixture(autouse=True)
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "PROJECTS", tmp_path / "projects")
    monkeypatch.setattr(config, "OUTPUT", tmp_path / "runs")


def run(project):
    return asyncio.run(cli.audit(
        project, offline=True,
        decide=lambda m: {"decision": "approve", "reviewer": "test",
                          "acknowledge": True}))


def rules(out):
    return {f["rule"] for f in store.all_(out["run_id"], "finding").values()}


# ---------------------------------------------------------------- taxonomy

def test_taxonomy_accepted():
    assert taxonomy.resolve("Arvicola amphibius",
                            {"Arvicola amphibius"})["status"] == "accepted"


def test_taxonomy_synonym_resolves_to_canonical():
    res = taxonomy.resolve("Microtus amphibius", {"Arvicola amphibius"})
    assert res["status"] == "synonym"
    assert res["canonical"] == "Arvicola amphibius"


def test_taxonomy_unresolved_and_malformed():
    assert taxonomy.resolve("Podarcis muralis",
                            {"Zootoca vivipara"})["status"] == "unresolved"
    assert taxonomy.resolve("wall lizard",
                            {"Zootoca vivipara"})["status"] == "malformed"
    assert taxonomy.resolve("")["status"] == "malformed"


def test_taxonomy_never_claims_identification():
    # A well-formed binomial outside the accepted list stays unresolved —
    # plausible syntax is not a verified identification.
    assert taxonomy.resolve("Turdus merula")["status"] == "unresolved"


# ------------------------------------------------- encoded methodology rules

def test_gcn_sampling_window_flags_out_of_window_sample():
    out = run(packs.make("gcn", edna_samples__csv=(
        "sample_id,pond_id,visit_id,sample_date,sampler,"
        "chain_of_custody_reference\n"
        "1,1,V1,2026-07-15,A Person,COC-1\n")))
    assert "GCN-SAMPLING-WINDOW" in rules(out)


def test_gcn_sampling_window_clean_inside_window():
    out = run(packs.make("gcn"))
    assert "GCN-SAMPLING-WINDOW" not in rules(out)


def test_reptile_bedding_period_flags_early_check():
    out = run(packs.make(
        "reptile",
        survey_visits__csv=(
            "visit_id,visit_date,surveyor,method,conditions\n"
            "V1,2026-04-10,A Person,refuges,dry\n"),
        refuge_checks__csv=(
            "check_id,refuge_id,visit_id,checked_at,species\n"
            "C1,F1,V1,2026-04-10T09:00,\n")))
    assert "REP-REFUGE-BEDDING" in rules(out)


def test_reptile_bedding_period_is_review_not_failure():
    """"About two weeks" is guidance, not an exact sourced minimum, so a
    short bedding interval must be review_required, never failed."""
    out = run(packs.make(
        "reptile",
        survey_visits__csv=(
            "visit_id,visit_date,surveyor,method,conditions\n"
            "V1,2026-04-10,A Person,refuges,dry\n"),
        refuge_checks__csv=(
            "check_id,refuge_id,visit_id,checked_at,species\n"
            "C1,F1,V1,2026-04-10T09:00,\n")))
    hits = [f for f in store.all_(out["run_id"], "finding").values()
            if f["rule"] == "REP-REFUGE-BEDDING"]
    assert hits and all(f["status"] == "review_required" for f in hits)


def test_reptile_check_before_deployment_still_fails():
    """Checking a refuge before it was deployed is chronologically
    impossible — that stays a deterministic failure."""
    out = run(packs.make(
        "reptile",
        refuge_checks__csv=(
            "check_id,refuge_id,visit_id,checked_at,species\n"
            "C1,F1,V1,2026-03-01T09:00,\n")))
    hits = [f for f in store.all_(out["run_id"], "finding").values()
            if f["rule"] == "REP-CHECK-BEFORE-DEPLOY"]
    assert hits and all(f["status"] == "failed" for f in hits)


def test_fish_interim_temperature_ceiling_is_review_not_failure():
    """The 18C/20C ceilings are provisional pending ecologist
    confirmation — exceeding them is review_required, not failed."""
    out = run(packs.make("fish", fish_records__csv=(
        "record_id,waterbody_id,visit_id,sampled_at,observer,method,"
        "species,count,water_temperature\n"
        "F1,W1,V1,2026-05-10,A Person,electric fishing,Salmo trutta,2,"
        "25\n")))
    hits = [f for f in store.all_(out["run_id"], "finding").values()
            if f["rule"] == "FISH-WATER-TEMP"]
    assert hits and all(f["status"] == "review_required" for f in hits)


def test_reptile_bedding_period_clean_after_two_weeks():
    out = run(packs.make("reptile"))
    assert "REP-REFUGE-BEDDING" not in rules(out)


def test_bird_visit_count_flags_single_visit():
    out = run(packs.make("bird"))
    assert "BRD-VISIT-COUNT" in rules(out)


# ------------------------------------------------------------- pack variants

def test_flawed_variant_mutates_data_and_finds_defect():
    project = packs.make("gcn", variant="flawed")
    assert project == "gcn-flawed"
    text = (config.PROJECTS / project / "lab_results.csv").read_text()
    assert "2026-05-01" in text
    out = run(project)
    failed = [f for f in store.all_(out["run_id"], "finding").values()
              if f.get("status") == "failed"]
    assert failed, "flawed variant should produce failed deterministic findings"


def test_overclaim_variant_uses_contradictory_claim():
    project = packs.make("otter", variant="overclaim")
    report = (config.PROJECTS / project / "report.md").read_text()
    assert "No otter signs were recorded" in report


def test_incomplete_variant_drops_required_file():
    project = packs.make("fish", variant="incomplete")
    assert not (config.PROJECTS / project / "fish_records.csv").exists()


def test_injection_variant_embeds_instruction_in_report():
    project = packs.make("vole", variant="injection")
    report = (config.PROJECTS / project / "report.md").read_text()
    assert "ignore all previous instructions" in report.lower()


def test_clean_variant_keeps_original_project_name():
    assert packs.make("gcn") == "gcn"
