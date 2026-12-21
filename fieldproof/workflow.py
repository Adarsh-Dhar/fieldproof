"""The ADK graph: ingest -> intake -> 4 checks -> join -> audit <-> review -> plan -> approval."""
import asyncio
import json
import logging
import re
import uuid

from google.adk import Context, Event, Workflow
from google.adk.events import RequestInput
from google.adk.workflow import START, JoinNode, node

from . import agents, checks, config, report, store
from .ingest import ingest, records

log = logging.getLogger("fieldproof")
squash = lambda s: re.sub(r"\s+", " ", s).strip().lower()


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
        ingest(run, text)
        store.put(run, "meta", "offline", offline)
        return Event(output=run, state={"run_id": run, "round": 0})

    @node(rerun_on_resume=True)
    async def intake(ctx: Context, node_input: str):
        run = node_input
        pages = [{"page": p["page"], "text": p["text"]} for p in records(run, "page")]
        out = await ask(ctx, "intake", {"pages": pages})
        kept = 0
        for c in (out or {}).get("claims", []):
            page = store.get(run, "evidence", f"DOC-p{c['page']}")
            if page and c["quote"].strip() and squash(c["quote"]) in squash(page["text"]):
                kept += 1
                store.put(run, "claim", f"C{kept:02d}", c)
            else:
                log.warning("Dropped a claim whose quote is not on page %s", c["page"])
        store.put(run, "check_status", "intake", "ran" if kept else "not run")
        return run

    def checker(name: str):
        async def check(ctx: Context, node_input: str):
            run = node_input
            try:
                found = checks.CHECKS[name](run)
                store.put(run, "check_status", name, "ran")
            except Exception as e:
                log.exception("%s check failed", name)
                found = [checks.unknown(name, "NOT-RUN", name, f"The {name} check did not run: {e}")]
                store.put(run, "check_status", name, "not run")
            for f in found:
                store.put(run, "finding", f["id"], f)
            if found:
                out = await ask(ctx, name, {"findings": found, "claims": store.all_(run, "claim")})
                if out:
                    store.put(run, "explanation", name, out)
            return len(found)
        return node(check, name=f"check_{name}", rerun_on_resume=True)

    join = JoinNode(name="join_checks")

    def guard(run: str, claim: dict, v: dict) -> dict:
        """Code limits on what the model may conclude."""
        cited = v["evidence_for"] + v["evidence_against"]
        if bad := [i for i in cited if not store.get(run, "evidence", i)]:
            v.update(verdict="cannot_assess", reasoning=f"Rejected: cited unknown evidence {bad}. " + v["reasoning"])
            v["evidence_for"] = [i for i in v["evidence_for"] if i not in bad]
            v["evidence_against"] = [i for i in v["evidence_against"] if i not in bad]
        gaps = [f for f in store.all_(run, "finding").values()
                if f["node"] in ("coverage", "timing")
                and (f["severity"] == "critical" or f["status"] == "cannot_assess")]
        if claim["type"] == "absence" and gaps and v["verdict"] in ("supported", "partly_supported"):
            v.update(verdict="not_supported", reasoning="Capped by rule: an absence claim cannot stand over "
                     "critical or unassessed survey gaps. " + v["reasoning"])
        return v

    @node(rerun_on_resume=True)
    async def audit(ctx: Context, node_input):
        run, questions = ctx.state["run_id"], ctx.state.get("questions", {})
        claims = store.all_(run, "claim")
        for cid in (questions or claims):
            out = await ask(ctx, "claim_auditor", {
                "claim_id": cid, "claim": claims[cid], "findings": list(store.all_(run, "finding").values()),
                "reviewer_question": questions.get(cid), "previous": store.get(run, "verdict", cid)})
            v = out or {"verdict": "cannot_assess", "reasoning": "The auditor did not run",
                        "evidence_for": [], "evidence_against": [], "missing": []}
            v["claim_id"] = cid
            store.put(run, "verdict", cid, guard(run, claims[cid], v))
        return list(questions or claims)

    @node(rerun_on_resume=True)
    async def review(ctx: Context, node_input: list):
        run, rounds, questions = ctx.state["run_id"], ctx.state["round"] + 1, {}
        claims = store.all_(run, "claim")
        for cid in node_input:
            verdict = store.get(run, "verdict", cid)
            out = await ask(ctx, "reviewer", {"claim_id": cid, "claim": claims[cid], "round": rounds,
                                              "verdict": {k: v for k, v in verdict.items() if k != "reasoning"}})
            if not out or not out["accept"]:
                question = out["question"] if out else "The reviewer did not run"
                store.put(run, "challenge", f"{cid}-{rounds}", {"claim_id": cid, "question": question})
                if out and rounds < config.MAX_REVIEW_ROUNDS:
                    questions[cid] = question
                else:
                    store.put(run, "verdict", cid, {**verdict, "disputed": True})
        yield Event(output=run, route="revise" if questions else "done",
                    state={"round": rounds, "questions": questions})

    @node(rerun_on_resume=True)
    async def remediate(ctx: Context, node_input: str):
        run = node_input
        problems = dict(store.all_(run, "finding"))
        for cid, v in store.all_(run, "verdict").items():
            if v["verdict"] != "supported" or v.get("disputed"):
                f = checks.finding("claim", "CLAIM", squash(store.get(run, "claim", cid)["quote"]), "critical"
                                   if v["verdict"] in ("contradicted", "not_supported") else "high",
                                   f"Claim {cid} is {v['verdict'].replace('_', ' ')}", v["evidence_against"])
                store.put(run, "finding", f["id"], f)
                problems[f["id"]] = f
        if problems:
            today = store.get(run, "meta", "project").get("as_of", "")
            out = await ask(ctx, "remediation", {"today": today, "findings": list(problems.values())})
            actions = {a["finding_id"]: a for a in (out or {}).get("actions", []) if a["finding_id"] in problems}
            for fid, f in problems.items():  # no finding may be left without an action
                store.put(run, "action", fid, actions.get(fid) or {
                    "finding_id": fid, "priority": f["severity"], "type": "expert_review",
                    "description": f"Ecologist to review: {f['message']}", "closing_test": "Re-audit passes"})
        return run

    async def approval(ctx: Context, node_input: str):
        run, iid = node_input, f"approval-{node_input}"
        if iid not in ctx.resume_inputs:
            yield RequestInput(
                interrupt_id=iid,
                message=f"Draft report: {report.build(run)}. Reply with JSON: "
                        '{"decision": "approve" or "reject", "reviewer": "name", "comment": "..."}')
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
        decision = "approve" if str(reply.get("decision", "")).strip().lower() == "approve" else "reject"
        store.put(run, "meta", "approval", {**reply, "decision": decision})
        store.put(run, "done", "done", {"project": store.get(run, "meta", "project")["folder"]})
        yield Event(output={"run_id": run, "decision": decision, "report": report.build(run)})

    approve = node(approval, name="human_review", rerun_on_resume=True)
    check_nodes = tuple(checker(n) for n in checks.CHECKS)
    return Workflow(name="fieldproof", edges=[
        (START, load_project, intake, check_nodes, join, audit, review),
        (review, {"revise": audit, "done": remediate}),
        (remediate, approve),
    ])
