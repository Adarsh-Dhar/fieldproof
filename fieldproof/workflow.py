"""The ADK graph: ingest -> intake -> 4 checks -> join -> audit <-> review -> plan -> approval."""
import asyncio
import json
import logging
import re
import uuid
from datetime import datetime, timezone

from google.adk import Context, Event, Workflow
from google.adk.events import RequestInput
from google.adk.workflow import START, JoinNode, node

from . import agents, checks, config, report, store
from .ingest import ingest, records

log = logging.getLogger("fieldproof")
squash = lambda s: re.sub(r"\s+", " ", s).strip().lower()

# An absolute absence claim can never be established by finite survey records.
ABSOLUTE_ABSENCE = re.compile(
    r"no bats? (are|is|'?re|were) (present|on (the|this|a|any) site|using|inhabiting|"
    r"occur|found)|absence of bats?|bats? (are|is) absent|no chiroptera|"
    r"bat[- ]free|supports? no bats?|no evidence that bats", re.I)
ACTION_TYPES = {"supply_evidence", "correct_wording", "provide_justification",
                "arrange_documentation", "additional_survey", "expert_review"}


def _status(run: str, key: str, value: str) -> None:
    store.put(run, "check_status", key, value)


def _is_absolute_absence(claim: dict) -> bool:
    return claim.get("type") == "species_absence" or \
        bool(ABSOLUTE_ABSENCE.search(claim.get("quote", "")))


def _valid_ids(run: str, ids: list) -> list:
    return [i for i in ids if store.lookup(run, i) is not None]


def _sanitize_finding(run: str, f: dict) -> dict:
    """Drop evidence references that do not resolve to a stored record."""
    bad = [i for i in f.get("evidence", []) if store.lookup(run, i) is None]
    if bad:
        log.warning("finding %s cited unknown evidence %s", f["id"], bad)
        f = {**f, "evidence": [i for i in f["evidence"] if i not in bad]}
    return f


def guard(run: str, claim: dict, v: dict) -> dict:
    """Code limits on what the model may conclude."""
    cited = v.get("evidence_for", []) + v.get("evidence_against", [])
    if bad := [i for i in cited if store.lookup(run, i) is None]:
        v.update(verdict="cannot_assess",
                 reasoning=f"Rejected: cited unknown evidence {bad}. " + v["reasoning"])
        v["evidence_for"] = [i for i in v["evidence_for"] if i not in bad]
        v["evidence_against"] = [i for i in v["evidence_against"] if i not in bad]

    # An absolute absence claim can never be 'supported' by survey records.
    if _is_absolute_absence(claim) and v["verdict"] in ("supported", "partly_supported"):
        v.update(verdict="cannot_assess",
                 reasoning="Capped by rule: finite survey records cannot establish an "
                           "absolute species absence. " + v["reasoning"])

    # An observed non-detection cannot stand over critical or unassessed gaps.
    gaps = [f for f in store.all_(run, "finding").values()
            if f["severity"] == "critical" or f["status"] in ("unknown", "not_run")]
    if claim.get("type") in ("absence", "species_absence") and gaps \
            and v["verdict"] in ("supported", "partly_supported"):
        v.update(verdict="not_supported",
                 reasoning="Capped by rule: a non-detection cannot be confirmed over "
                           "critical or unassessed survey gaps. " + v["reasoning"])

    # 'supported' requires at least one valid supporting evidence reference.
    if v["verdict"] == "supported" and not _valid_ids(run, v.get("evidence_for", [])):
        v.update(verdict="cannot_assess",
                 reasoning="Downgraded: a 'supported' verdict requires at least one "
                           "valid supporting evidence reference. " + v["reasoning"])
    return v


def build_workflow(model=None, offline: bool = False) -> Workflow:
    team = agents.build(model)

    async def ask(ctx: Context, name: str, payload: dict):
        """Run one agent with retries. Returns a dict, or None if it could not run."""
        for attempt in range(config.AGENT_RETRIES + 1):
            try:
                out = await ctx.run_node(team[name], node_input=json.dumps(payload, default=str))
                if out is not None:
                    return team[name].output_schema.model_validate(out).model_dump()
            except Exception as e:  # model, quota or schema failure must not pass silently
                log.warning("%s attempt %s failed: %s", name, attempt + 1, e)
                await asyncio.sleep(2 ** attempt if attempt < config.AGENT_RETRIES else 0)
        return None

    def load_project(node_input):
        text = node_input if isinstance(node_input, str) else "".join(p.text or "" for p in node_input.parts)
        run = uuid.uuid4().hex[:8]
        try:
            ingest(run, text)
            store.put(run, "meta", "offline", offline)
            _status(run, "ingestion", "ran")
        except Exception as e:
            _status(run, "ingestion", "not_run")
            store.put(run, "meta", "ingestion_error", str(e))
            raise
        return Event(output=run, state={"run_id": run, "round": 0})

    @node(rerun_on_resume=True)
    async def intake(ctx: Context, node_input: str):
        run = node_input
        pages = [{"page": p["page"], "locator": p.get("locator"), "text": p["text"]}
                 for p in records(run, "page")]
        out = await ask(ctx, "intake", {"pages": pages})
        kept = dropped = 0
        for c in (out or {}).get("claims", []):
            page = store.get(run, "page", f"DOC-p{c['page']}")
            if page and c["quote"].strip() and squash(c["quote"]) in squash(page["text"]):
                kept += 1
                store.put(run, "claim", f"C{kept:02d}", {**c, "claim_id": f"C{kept:02d}"})
            else:
                dropped += 1
                log.warning("Dropped a claim whose quote is not on page %s", c["page"])
        meta = store.get(run, "meta", "project") or {}
        notes = {**meta, "report_notes": {
            "limitations": (out or {}).get("limitations", []),
            "deviations": (out or {}).get("deviations", [])}}
        store.put(run, "meta", "project", notes)
        # An empty extraction is an incomplete audit, not a clean pass.
        _status(run, "intake", "ran" if kept else ("incomplete" if out is not None else "not_run"))
        _status(run, "claim_audit", "not_run" if not kept else "pending")
        if dropped:
            log.warning("intake dropped %s claim(s) that failed quote validation", dropped)
        return run

    def checker(name: str):
        async def check(ctx: Context, node_input: str):
            run = node_input
            try:
                found = checks.CHECKS[name](run)
                _status(run, f"{name}_check", "ran")
            except Exception as e:
                log.exception("%s check failed", name)
                found = [checks.notrun(name, "NOT-RUN", name,
                                       f"The {name} check did not run: {e}")]
                _status(run, f"{name}_check", "not_run")
            for f in found:
                store.put(run, "finding", f["id"], _sanitize_finding(run, f))
            if found:
                out = await ask(ctx, name, {"findings": found,
                                            "claims": store.all_(run, "claim")})
                _status(run, f"{name}_explanation", "ran" if out else "not_run")
                if out:
                    store.put(run, "explanation", name, out)
            else:
                _status(run, f"{name}_explanation", "not_applicable")
            return len(found)
        return node(check, name=f"check_{name}", rerun_on_resume=True)

    join = JoinNode(name="join_checks")

    @node(rerun_on_resume=True)
    async def audit(ctx: Context, node_input):
        run, questions = ctx.state["run_id"], ctx.state.get("questions", {})
        claims = store.all_(run, "claim")
        failures = 0
        for cid in (questions or claims):
            out = await ask(ctx, "claim_auditor", {
                "claim_id": cid, "claim": claims[cid],
                "findings": list(store.all_(run, "finding").values()),
                "reviewer_question": questions.get(cid),
                "previous": store.get(run, "verdict", cid)})
            if out is None:
                failures += 1
                out = {"verdict": "cannot_assess",
                       "reasoning": "The auditor did not run; this claim cannot be assessed",
                       "evidence_for": [], "evidence_against": [], "missing": []}
            v = dict(out)
            v["claim_id"] = cid
            store.put(run, "verdict", cid, guard(run, claims[cid], v))
        total = len(questions or claims)
        _status(run, "claim_audit",
                "not_run" if total == 0 else
                "ran" if failures == 0 else "partial" if failures < total else "not_run")
        return list(questions or claims)

    @node(rerun_on_resume=True)
    async def review(ctx: Context, node_input: list):
        run, rounds, questions = ctx.state["run_id"], ctx.state["round"] + 1, {}
        claims = store.all_(run, "claim")
        failures = 0
        for cid in node_input:
            verdict = store.get(run, "verdict", cid)
            out = await ask(ctx, "reviewer", {"claim_id": cid, "claim": claims[cid],
                                              "round": rounds,
                                              "verdict": {k: v for k, v in verdict.items()
                                                          if k != "reasoning"}})
            if out is None:
                failures += 1
                out = {"accept": False, "question": "The reviewer did not run",
                       "evidence_ids": [], "challenge_reason": ""}
            if not out["accept"]:
                challenge = {"claim_id": cid, "round": rounds,
                             "question": out.get("question", ""),
                             "evidence_ids": _valid_ids(run, out.get("evidence_ids", [])),
                             "challenge_reason": out.get("challenge_reason", "")}
                store.put(run, "challenge", f"{cid}-{rounds}", challenge)
                if rounds < config.MAX_REVIEW_ROUNDS:
                    questions[cid] = out.get("question", "")
                else:
                    store.put(run, "verdict", cid, {**verdict, "disputed": True})
                    store.put(run, "review_status", cid, "disputed")
        _status(run, "adversarial_review",
                "not_run" if not node_input else
                "ran" if failures == 0 else "partial")
        yield Event(output=run, route="revise" if questions else "done",
                    state={"round": rounds, "questions": questions})

    @node(rerun_on_resume=True)
    async def remediate(ctx: Context, node_input: str):
        run = node_input
        problems = dict(store.all_(run, "finding"))
        for cid, v in store.all_(run, "verdict").items():
            if v["verdict"] != "supported" or v.get("disputed"):
                f = checks.finding(
                    "claim", "CLAIM-ABSENCE-LIMIT" if _is_absolute_absence(
                        store.get(run, "claim", cid) or {}) else "CLAIM",
                    squash((store.get(run, "claim", cid) or {}).get("quote", cid)),
                    "critical" if v["verdict"] in ("contradicted", "not_supported") else "high",
                    f"Claim {cid} is {v['verdict'].replace('_', ' ')}",
                    _valid_ids(run, v.get("evidence_against", [])))
                store.put(run, "finding", f["id"], f)
                problems[f["id"]] = f
        valid_actions = set()
        if problems:
            today = (store.get(run, "meta", "project") or {}).get("as_of", "")
            out = await ask(ctx, "remediation", {"today": today,
                                                 "findings": list(problems.values())})
            _status(run, "remediation", "ran" if out else "not_run")
            actions = {}
            for a in (out or {}).get("actions", []):
                fid = a.get("finding_id")
                if fid not in problems:
                    log.warning("remediation invented action for unknown finding %s", fid)
                    continue
                if a.get("type") not in ACTION_TYPES or not (a.get("closing_test") or "").strip():
                    log.warning("remediation action for %s failed validation", fid)
                    continue
                actions[fid] = a
                valid_actions.add(fid)
            for fid, f in problems.items():  # no finding may be left without an action
                store.put(run, "action", fid, actions.get(fid) or {
                    "finding_id": fid, "priority": f["severity"], "type": "expert_review",
                    "description": f"Ecologist to review: {f['message']}",
                    "depends_on": [], "earliest_date": "",
                    "closing_test": "Re-audit shows the finding resolved."})
        else:
            _status(run, "remediation", "not_applicable")
        return run

    async def approval(ctx: Context, node_input: str):
        run, iid = node_input, f"approval-{node_input}"
        critical = [f for f in store.all_(run, "finding").values() if f["severity"] == "critical"]
        disputed = [cid for cid, v in store.all_(run, "verdict").items() if v.get("disputed")]
        pending_note = (f"{len(critical)} critical finding(s), {len(disputed)} disputed "
                        "claim(s) remain open. " if critical or disputed else "")
        if iid not in ctx.resume_inputs:
            yield RequestInput(
                interrupt_id=iid,
                message=f"{pending_note}Draft report: {report.build(run)}\n\n"
                        "Reply with JSON: {\"decision\": \"approve\" or \"reject\", "
                        "\"reviewer\": \"name\", \"comment\": \"...\", "
                        "\"acknowledge\": true} — acknowledging this is an evidence "
                        "review, not a scientific certification.")
            return
        reply = ctx.resume_inputs[iid]
        if isinstance(reply, dict) and "result" in reply:
            reply = reply["result"]
        if isinstance(reply, str):
            try:
                reply = json.loads(reply)
            except ValueError:
                reply = {"decision": reply}
        reply = reply if isinstance(reply, dict) else {}
        reviewer = str(reply.get("reviewer", "")).strip()
        decision = str(reply.get("decision", "")).strip().lower()
        ack = bool(reply.get("acknowledge"))
        # Approval requires a named reviewer and the evidence-review acknowledgement.
        if decision == "approve" and (not reviewer or not ack):
            decision, reviewer_note = "reject", \
                "approval refused: reviewer name and evidence-review acknowledgement required"
        else:
            reviewer_note = ""
        if decision not in ("approve", "reject"):
            decision = "reject"
        record = {**reply, "decision": decision, "reviewer": reviewer,
                  "timestamp": datetime.now(timezone.utc).isoformat(),
                  "evidence_review_acknowledged": ack, "note": reviewer_note}
        store.put(run, "meta", "approval", record)
        _status(run, "approval", "ran")
        store.put(run, "done", "done",
                  {"project": (store.get(run, "meta", "project") or {})["folder"],
                   "decision": decision, "reviewer": reviewer})
        yield Event(output={"run_id": run, "decision": decision, "report": report.build(run)})

    approve = node(approval, name="human_review", rerun_on_resume=True)
    check_nodes = tuple(checker(n) for n in checks.CHECKS)
    return Workflow(name="fieldproof", edges=[
        (START, load_project, intake, check_nodes, join, audit, review),
        (review, {"revise": audit, "done": remediate}),
        (remediate, approve),
    ])
