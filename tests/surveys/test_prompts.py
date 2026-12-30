"""Agent prompt construction: the trusted rulebook summary must reflect
the selected module's encoded, review-required and not-assessed rules —
and must never leak another module's thresholds."""
from fieldproof import agents
from fieldproof.surveys.registry import MODULES


def instruction(module_id, node="timing"):
    team = agents.build(module=MODULES[module_id])
    return team[node].instruction


def test_gcn_prompt_mentions_encoded_window_and_no_blanket_gap():
    text = instruction("england.gcn_edna")
    assert "GCN-SAMPLING-WINDOW" in text
    assert "season, effort and protocol conditions are not encoded" \
        not in text
    # The summary distinguishes encoded from not-assessed requirements.
    assert "NOT assessed" in text or "not_assessed" in text or \
        "NOT-ASSESSED" in text


def test_reptile_prompt_separates_encoded_and_unassessed():
    text = instruction("england.reptile_presence_absence")
    # Encoded season/bedding checks are named...
    assert "REP-SEASON" in text
    assert "REP-REFUGE-BEDDING" in text
    # ...and the residual unassessed gap stays visible as its own rule.
    assert "REP-PROTOCOL-NOT-ASSESSED" in text
    # The timing instruction no longer claims all effort/season is
    # unassessed; it must tell the agent to use this run's check results.
    timing = instruction("england.reptile_presence_absence", "timing")
    assert "were not assessed" not in timing
    assert "check statuses" in timing or "did not" in timing


def test_timing_prompt_does_not_claim_all_effort_unassessed():
    for mid in ("england.gcn_edna", "england.freshwater_fish_survey"):
        text = instruction(mid, "timing")
        assert "survey-effort adequacy were not assessed" not in text


def test_cross_module_prompts_do_not_leak_foreign_rules():
    gcn = instruction("england.gcn_edna")
    for foreign in ("REP-", "BRD-", "FISH-", "MAC-", "OTT-", "WVO-",
                    "BDG-", "DOR-", "BFT-", "POL-"):
        assert foreign not in gcn
    reptile = instruction("england.reptile_presence_absence")
    assert "GCN-SAMPLING-WINDOW" not in reptile
