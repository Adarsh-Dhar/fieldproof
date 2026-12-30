"""Tests for the Phase-4 evidence-schema extensions (B1-B11).

Each test builds a synthetic pack through ``packs.make`` (real ingest path)
and asserts the new deterministic checks fire — or stay quiet — as
intended. Synthetic fixtures only; no ecological thresholds are asserted.
"""
import asyncio

import pytest

from fieldproof import cli, config, store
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


def statuses_for(out, rule):
    return [f["status"] for f in store.all_(out["run_id"], "finding").values()
            if f["rule"] == rule]


def any_status(out, rule, wanted=("failed", "review_required")):
    return any(s in wanted for s in statuses_for(out, rule))


# B1 badgers — territory mapping -------------------------------------------------

def test_badger_mapping_checked_over_planned_fails():
    p = packs.make("badger", territory_mappings__csv=(
        "mapping_id,sett_id,visit_id,mapping_start,mapping_end,"
        "station_count_planned,station_count_checked\n"
        "MAP1,S1,V1,2026-04-01,2026-04-03,2,3\n"))
    out = run(p)
    assert "failed" in statuses_for(out, "BDG-MAPPING-COUNT")


def test_badger_mapping_clean_links():
    p = packs.make("badger", territory_mappings__csv=(
        "mapping_id,sett_id,visit_id,mapping_start,mapping_end,"
        "station_count_planned,station_count_checked\n"
        "MAP1,S1,V1,2026-04-01,2026-04-03,3,3\n"),
        bait_stations__csv="station_id,mapping_id,lat,lon\nST1,MAP1,52.0,-1.5\n")
    out = run(p)
    assert statuses_for(out, "BDG-MAPPING-COUNT") == []


# B2 breeding birds — playback + sunrise timing -------------------------------------

def test_bird_playback_event_without_flag_review():
    p = packs.make("bird", playback_events__csv=(
        "playback_event_id,visit_id,event_time_local,target_species,"
        "track_or_audio_ref,duration_seconds,operator\n"
        "PE1,V1,06:30,Turdus merula,track-1,60,A Person\n"))
    out = run(p)
    assert any_status(out, "BRD-PLAYBACK")


# B3 butterfly transect sections ------------------------------------------------------

def test_butterfly_duplicate_section_order_fails():
    p = packs.make("butterfly", transect_sections__csv=(
        "section_id,transect_id,section_order,recording_width_m\n"
        "S1,T1,1,5\nS2,T1,1,5\n"))
    out = run(p)
    assert "failed" in statuses_for(out, "BFT-SECTION-ORDER")


def test_butterfly_bad_width_fails():
    p = packs.make("butterfly", transect_sections__csv=(
        "section_id,transect_id,section_order,recording_width_m\n"
        "S1,T1,1,wide\n"))
    out = run(p)
    assert "failed" in statuses_for(out, "BFT-SECTION-DATA")


def test_butterfly_clean_section():
    p = packs.make("butterfly", transect_sections__csv=(
        "section_id,transect_id,section_order,recording_width_m,"
        "section_name\nS1,T1,1,5,north\n"))
    out = run(p)
    # The site-level "counts not linked to sections" review is expected —
    # the pack's counts carry no section_id. No per-section failures.
    assert "failed" not in statuses_for(out, "BFT-SECTION-ORDER")
    assert "failed" not in statuses_for(out, "BFT-SECTION-DATA")


# B4 dormice — handling events -------------------------------------------------------------

def test_dormouse_handling_without_outcome_review():
    p = packs.make("dormouse",
        tube_checks__csv=(
            "check_id,box_id,visit_id,checked_at,observer,result,species\n"
            "C1,B1,V1,2026-05-10T09:00,A Person,animal found,"
            "Muscardinus avellanarius\n"),
        animal_handling_events__csv=(
            "event_id,check_id,visit_id,animal_found,handling_occurred\n"
            "E1,C1,V1,yes,yes\n"))
    out = run(p)
    assert any_status(out, "DOR-HANDLING-DOC") or \
        any_status(out, "DOR-HANDLING-LICENCE")


def test_dormouse_handling_licence_review():
    p = packs.make("dormouse",
        tube_checks__csv=(
            "check_id,box_id,visit_id,checked_at,observer,result,species\n"
            "C1,B1,V1,2026-05-10T09:00,A Person,animal found,"
            "Muscardinus avellanarius\n"),
        animal_handling_events__csv=(
            "event_id,check_id,visit_id,animal_found,handling_occurred,"
            "handler_name,handling_method,action_taken\n"
            "E1,C1,V1,yes,yes,A Person,standard,released\n"))
    out = run(p)
    assert "review_required" in statuses_for(out, "DOR-HANDLING-LICENCE")


# B5 freshwater fish — electrofishing settings ------------------------------------------------

def test_fish_electric_visit_without_settings_review():
    # pack visit method is 'electric fishing'; no settings table supplied
    p = packs.make("fish")
    out = run(p)
    assert "review_required" in statuses_for(out, "FISH-EQUIPMENT")


def test_fish_settings_calibration_after_survey_fails():
    p = packs.make("fish", electrofishing_settings__csv=(
        "settings_id,visit_id,voltage_v,current_a,calibration_date\n"
        "ES1,V1,300,2,2026-06-01\n"))
    out = run(p)
    assert "failed" in statuses_for(out, "FISH-EQUIPMENT-VALUES")


def test_fish_settings_bad_number_fails():
    p = packs.make("fish", electrofishing_settings__csv=(
        "settings_id,visit_id,voltage_v,current_a,calibration_date\n"
        "ES1,V1,high,2,2026-04-01\n"))
    out = run(p)
    assert "failed" in statuses_for(out, "FISH-EQUIPMENT-VALUES")


# B6 GCN eDNA — subsamples and lab QC -------------------------------------------------------------

def test_gcn_lab_qc_failed_control_review():
    p = packs.make("gcn", lab_qc__csv=(
        "qc_id,result_id,lab_batch_id,qc_name,qc_type,expected_outcome,"
        "observed_outcome,qc_status\n"
        "QC1,R1,B1,positive control,positive_control,pass,fail,failed\n"))
    out = run(p)
    assert "review_required" in statuses_for(out, "GCN-LAB-QC")


def test_gcn_lab_qc_unlinked_review():
    p = packs.make("gcn", lab_qc__csv=(
        "qc_id,qc_name,qc_type,expected_outcome,observed_outcome,qc_status\n"
        "QC1,blank,extraction_blank,absent,absent,pass\n"))
    out = run(p)
    assert any_status(out, "GCN-LAB-QC")


def test_gcn_subsample_duplicate_number():
    p = packs.make("gcn", edna_subsamples__csv=(
        "subsample_id,sample_id,subsample_number,volume_ml\n"
        "SS1,1,1,250\nSS2,1,1,250\n"))
    out = run(p)
    assert any_status(out, "GCN-SUBSAMPLE-NUMBER") or \
        any_status(out, "GCN-SUBSAMPLES")


# B7 macroinvertebrates — typed effort ------------------------------------------------------------------

def test_macro_effort_negative_duration_fails():
    p = packs.make("macro", sample_effort__csv=(
        "effort_id,sample_id,method,duration_seconds\n"
        "E1,S1,kick sample,-5\n"))
    out = run(p)
    assert any_status(out, "MAC-EFFORT-VALUES") or \
        any_status(out, "MAC-EFFORT")


def test_macro_effort_satisfies_requirement():
    p = packs.make("macro", sample_effort__csv=(
        "effort_id,sample_id,method,duration_seconds,replicate_number,"
        "replicate_total,field_protocol_ref\n"
        "E1,S1,kick sample,300,1,1,PROT-1\n"))
    out = run(p)
    assert statuses_for(out, "MAC-EFFORT") == []


# B8 otters — sign ageing and holts ------------------------------------------------------------------------

def test_otter_sign_age_bad_vocab():
    p = packs.make("otter", sign_assessments__csv=(
        "assessment_id,sign_id,assessed_at,age_category,confidence\n"
        "SA1,G1,2026-05-10,ancient,very_sure\n"))
    out = run(p)
    assert any_status(out, "OTT-SIGN-AGE")


def test_otter_holt_check_links():
    p = packs.make("otter", holt_checks__csv=(
        "holt_check_id,reach_id,visit_id,holt_id,entrance_condition\n"
        "H1,R1,V1,HOLT1,good\n"))
    out = run(p)
    # sparse holt record legitimately raises both evidence reviews
    assert statuses_for(out, "OTT-HOLT-EVIDENCE") and all(
        s == "review_required" for s in statuses_for(out, "OTT-HOLT-EVIDENCE"))


# B9 pollinators — FIT patches ---------------------------------------------------------------------------------

def test_pollinator_patches_without_link_review():
    p = packs.make("pollinator", fit_patches__csv=(
        "patch_id,visit_id,target_plant_scientific_name,patch_area_cm2,"
        "floral_unit_count\nP1,V1,Crataegus monogyna,100,20\n"))
    out = run(p)
    assert "review_required" in statuses_for(out, "POL-PATCH-LINK")


def test_pollinator_patch_bad_values_fail():
    p = packs.make("pollinator", fit_patches__csv=(
        "patch_id,visit_id,target_plant_scientific_name,patch_area_cm2,"
        "floral_unit_count\nP1,V1,Crataegus monogyna,-5,-1\n"),
        pollinator_observations__csv=(
            "observation_id,visit_id,species,count,datetime,count_type,"
            "substrate,observer,method,patch_id\n"
            "P1,V1,Bombus terrestris,5,2026-05-10T11:00,individuals,"
            "Crataegus monogyna,A Person,fit_bee_walk,P1\n"))
    out = run(p)
    assert "failed" in statuses_for(out, "POL-PATCH-VALUES")


# B10 reptiles — sunrise timing ------------------------------------------------------------------------------------

def test_reptile_sunrise_timing_emitted():
    p = packs.make("reptile", survey_visits__csv=(
        "visit_id,visit_date,surveyor,method,conditions,"
        "start_time_local,end_time_local,sunrise_local\n"
        "V1,2026-05-10,A Person,refuges,dry,09:00,17:00,05:12\n"))
    out = run(p)
    assert statuses_for(out, "REP-SUNRISE-TIMING") or \
        statuses_for(out, "REP-SUNRISE")


# B11 water voles — bank habitat ---------------------------------------------------------------------------------------

def test_water_vole_bad_bank_side_fails():
    p = packs.make("vole", bank_habitat_assessments__csv=(
        "assessment_id,reach_id,visit_id,bank_side\nBA1,R1,V1,bogus\n"))
    out = run(p)
    assert any_status(out, "WVO-BANK-SIDE")


def test_water_vole_bank_assessment_clean():
    p = packs.make("vole", bank_habitat_assessments__csv=(
        "assessment_id,reach_id,visit_id,bank_side,bank_height_m,"
        "bank_profile,substrate_type\n"
        "BA1,R1,V1,left,1.5,steep,earth\n"))
    out = run(p)
    assert statuses_for(out, "WVO-BANK-HABITAT") == []


if __name__ == "__main__":
    raise SystemExit(pytest.main([__file__, "-q"]))
