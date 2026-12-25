"""Tests for GET /runs/{run_id}/trace — the evidence traceability graph."""
import asyncio

import pytest
from fastapi.testclient import TestClient

from demo import make_demo
from fieldproof import api, cli, config, store

ORIG_ROOT = make_demo.ROOT


@pytest.fixture(scope="module")
def env(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("traceenv")
    old_projects, old_output = config.PROJECTS, config.OUTPUT
    config.PROJECTS = tmp / "projects"
    config.OUTPUT = tmp / "runs"
    make_demo.ROOT = tmp / "projects"
    make_demo.make("flawed", True)
    make_demo.make("clean", False)
    yield tmp
    config.PROJECTS, config.OUTPUT = old_projects, old_output
    make_demo.ROOT = ORIG_ROOT


@pytest.fixture()
def client(env, monkeypatch):
    monkeypatch.setattr(api, "API_KEY", "")
    return TestClient(api.app)


def audit(project: str) -> str:
    """Full offline audit — claims, verdicts, findings and actions are all
    produced by the pipeline, which the trace graph needs."""
    out = asyncio.run(cli.audit(
        project, offline=True,
        decide=lambda m, run_id=None: {"decision": "approve",
                                       "reviewer": "test", "acknowledge": True}))
    return out["run_id"]


@pytest.fixture(scope="module")
def flawed_run(env):
    return audit("flawed")


@pytest.fixture(scope="module")
def clean_run(env):
    return audit("clean")


def links_from(trace, src):
    return [l for l in trace["links"] if l["from"] == src]


def links_to(trace, dst):
    return [l for l in trace["links"] if l["to"] == dst]


def node(trace, nid):
    return next((n for n in trace["nodes"] if n["id"] == nid), None)


def test_trace_endpoint_shape(client, flawed_run):
    r = client.get(f"/runs/{flawed_run}/trace")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["run_id"] == flawed_run
    assert body["project"] == "flawed"
    assert body["manifest_sha256"]
    for key in ("nodes", "links", "dangling", "stats"):
        assert key in body
    assert body["stats"]["claims"] > 0
    assert body["stats"]["findings"] > 0


def test_unknown_run_404(client):
    assert client.get("/runs/no-such-run/trace").status_code == 404


def test_file_nodes_carry_sha256(client, flawed_run):
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    files = [n for n in trace["nodes"] if n["kind"] == "file"]
    assert files
    for f in files:
        assert len(f["sha256"]) == 64, f["id"]


def test_claim_to_page_extraction_link(client, flawed_run):
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    claims = [n for n in trace["nodes"] if n["kind"] == "claim"]
    assert claims
    extracted = [l for l in trace["links"] if l["rel"] == "extracted_from"]
    assert extracted, "expected claim→page extraction links"
    for l in extracted:
        assert node(trace, l["to"]) is not None or any(
            d["ref"] == l["to"] for d in trace["dangling"])


def test_observation_provenance_and_hash(client, flawed_run):
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    obs = node(trace, "OBS-1")
    assert obs and obs["kind"] == "observation"
    assert obs["hash_verified"] is True
    stored = links_from(trace, "OBS-1")
    assert any(l["rel"] == "stored_in" and l["to"].startswith("file:")
               for l in stored)
    assert any(l["rel"] == "belongs_to" and l["to"] == "SV-1"
               for l in stored)


def test_dangling_reference_surfaced(client, flawed_run):
    """OBS-3 points at SV-99 which was never submitted — must be flagged."""
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    assert any(d["from"] == "OBS-3" and d["ref"] == "SV-99"
               and d["rel"] == "belongs_to" for d in trace["dangling"])
    obs3_links = links_from(trace, "OBS-3")
    assert any(l["to"] == "SV-99" and l.get("missing") for l in obs3_links)


def test_finding_links_to_geo_feature(client, flawed_run):
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    about = [l for l in trace["links"]
             if l["rel"] == "about" and ":" in l["to"]]
    assert about, "expected findings to resolve subjects to geo features"
    for l in about:
        assert node(trace, l["to"]) is not None


def test_claim_verdict_citations(client, flawed_run):
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    claim = next(n for n in trace["nodes"]
                 if n["kind"] == "claim" and n.get("verdict"))
    assert claim["verdict"] in ("supported", "partly_supported",
                                "not_supported", "contradicted",
                                "cannot_assess")
    cites = links_from(trace, claim["id"])
    assert any(l["rel"].startswith("verdict_cites") for l in cites) \
        or any(l["rel"] == "extracted_from" for l in cites)


def test_action_remediates_finding(client, flawed_run):
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    actions = [n for n in trace["nodes"] if n["kind"] == "action"]
    assert actions
    rem = [l for l in trace["links"] if l["rel"] == "remediates"]
    assert rem
    for l in rem:
        assert node(trace, l["to"]) is not None


def test_run_snapshot_isolation(client, flawed_run, clean_run):
    flawed = client.get(f"/runs/{flawed_run}/trace").json()
    clean = client.get(f"/runs/{clean_run}/trace").json()
    # flawed has the SV-99 dangling ref; clean must not
    assert any(d["ref"] == "SV-99" for d in flawed["dangling"])
    assert not any(d["ref"] == "SV-99" for d in clean["dangling"])
    f_ids = {n["id"] for n in flawed["nodes"]}
    c_ids = {n["id"] for n in clean["nodes"]}
    # node ids may coincide (same synthetic data) but payloads are separate
    assert flawed["run_id"] != clean["run_id"]
    assert f_ids & c_ids  # shared synthetic ids are expected


def test_reasoning_mentions_are_labelled_separately(client, flawed_run):
    """IDs mentioned in model reasoning are textual mentions, not formal
    citations: existing IDs link, missing IDs dangle, and neither becomes
    evidence_for/evidence_against."""
    claims = store.all_(flawed_run, "claim")
    cid = sorted(claims)[0]
    store.put(flawed_run, "verdict", cid, {
        "claim_id": cid, "verdict": "cannot_assess",
        "reasoning": "Cross-check OBS-1 and OBS-99 in the field notes.",
        "evidence_for": [], "evidence_against": []})
    trace = client.get(f"/runs/{flawed_run}/trace").json()
    mentions = [l for l in trace["links"]
                if l["rel"] == "reasoning_mentions" and l["from"] == cid]
    targets = {l["to"] for l in mentions}
    assert "OBS-1" in targets and "OBS-99" in targets
    for l in mentions:
        assert l.get("structured_citation") is False
        assert l.get("source") == "model_reasoning"
    # OBS-1 resolves to a real node; OBS-99 is an unresolved reference.
    assert node(trace, "OBS-1") is not None
    assert any(d["from"] == cid and d["ref"] == "OBS-99"
               for d in trace["dangling"])
    # Mentions never masquerade as formal citations — checked on the
    # links emitted for this claim specifically.
    assert not any(
        l["rel"] in ("verdict_cites_for", "verdict_cites_against")
        and l["to"] in ("OBS-1", "OBS-99") and l["from"] == cid
        for l in trace["links"])


def test_trace_endpoint_is_read_only(client, clean_run):
    before_findings = len(store.all_(clean_run, "finding"))
    before_jobs = dict(store.jobs())
    r = client.get(f"/runs/{clean_run}/trace")
    assert r.status_code == 200
    assert len(store.all_(clean_run, "finding")) == before_findings
    assert store.jobs() == before_jobs
