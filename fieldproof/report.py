"""Build the audit report from stored records, including re-audit comparison."""
from datetime import datetime, timezone

from . import checks, config, store
from .surveys.registry import module_for_meta, module_for_run
from .surveys.rulebooks import load_rulebook


def _describe(run: str, evid: str) -> str:
    """Human-readable source location for an evidence ID."""
    doc = store.lookup(run, evid)
    if doc is None:
        return f"{evid} (not found)"
    kind = doc.get("kind", "")
    if kind == "page":
        text = (doc.get("text") or "").strip().replace("\n", " ")
        excerpt = f' — "{text[:160]}{"…" if len(text) > 160 else ""}"' \
            if text else ""
        return (f"{doc.get('source_file', 'report')} — "
                f"{doc.get('locator', 'page ' + str(doc.get('page')))}{excerpt}")
    if kind in ("observation", "survey", "weather", "pond", "sample",
                "lab_result", "refuge", "refuge_check"):
        return (f"{doc.get('source_file', kind + 's.csv')} — row {doc.get('source_row', '?')} "
                f"({doc.get('source_id') or doc.get('id')})")
    if kind == "geojson":
        return f"{doc.get('file', evid)}"
    return evid


def _evidence_files(run: str, evid: str) -> set:
    """Source files behind an evidence ID (for change detection)."""
    doc = store.lookup(run, evid)
    if not doc:
        return set()
    for key in ("source_file", "file"):
        if doc.get(key):
            return {doc[key]}
    return set()


# Findings produced by agent stages rather than a deterministic check do not
# have a "{node}_check" status entry; they map to the producing stage's key.
_NODE_STATUS_KEY = {"claim": "claim_audit"}


def _status_key(node: str) -> str:
    return _NODE_STATUS_KEY.get(node, f"{node}_check")


# Registered closing verifiers for non-deterministic findings, keyed by
# finding node. A verifier is a callable (run, finding) -> bool that can
# positively confirm a finding is closed; without one, an AI-only finding
# that disappears is never auto-resolved — it requires human review.
CLOSING_VERIFIERS: dict = {}

# Human dispositions that count as an explicit resolution decision. Stored
# as kind 'disposition', id = finding id. Accepting a finding is NOT a
# resolution — only an explicit resolved/closed judgement counts.
_DISPOSITION_RESOLVED = {"resolved", "closed"}
_DISPOSITION_NOT_APPLICABLE = "not_applicable"
_DISPOSITION_DECISIONS = _DISPOSITION_RESOLVED | {_DISPOSITION_NOT_APPLICABLE}


def _valid_disposition(run: str, fid: str):
    """Return the stored human disposition for a disappeared finding, or
    None when it is absent or fails validation.

    A usable disposition needs a recognised decision, a named reviewer, an
    explanatory note, a timestamp, and evidence IDs that all resolve inside
    this run's snapshot (resolved/closed additionally require at least one).
    """
    d = store.get(run, "disposition", fid)
    if not isinstance(d, dict):
        return None
    decision = str(d.get("decision", "")).strip().lower()
    if decision not in _DISPOSITION_DECISIONS:
        return None
    if not str(d.get("reviewer", "")).strip():
        return None
    if not str(d.get("note", "")).strip():
        return None
    if not str(d.get("timestamp", "")).strip():
        return None
    ev = d.get("evidence_ids")
    if not isinstance(ev, list):
        return None
    if decision in _DISPOSITION_RESOLVED and not ev:
        return None
    for eid in ev:
        if not isinstance(eid, str) or store.lookup(run, eid) is None:
            return None
    return {**d, "decision": decision}


def _api_run_id(internal: str) -> str:
    """Best API-addressable id for an internal run (job id when one exists)."""
    for aid, rec in store.jobs().items():
        if rec.get("run_id") == internal or aid == internal:
            return aid
    return internal


def _closing_test_result(run: str, finding: dict, action: dict,
                         check_cache: dict) -> dict:
    """Structured outcome of a finding's closing test on `run`.

    A deterministic finding may resolve only when the check that produced it
    ran to completion in this run, was re-executed, and no longer emits the
    finding (same rule and subject). A finding whose node has no deterministic
    check is AI-only: it resolves only via a registered closing verifier or
    an explicit human disposition — a completed audit alone proves nothing.
    The result is persisted under kind 'close_test' (idempotent: a recorded
    result for the same closing test is reused) so the audit trail records
    exactly what was executed.
    """
    fid = finding["id"]
    closing = (action.get("closing_test") or "").strip()
    node = finding.get("node", "")
    node_check = _status_key(node)
    prior = store.get(run, "close_test", fid)
    if prior and prior.get("closing_test") == closing \
            and prior.get("result") in ("passed", "failed"):
        return prior
    status = store.get(run, "check_status", node_check)
    rec = {"finding_id": fid, "closing_test": closing, "check": node_check,
           "check_status": status, "result": "not_run"}
    if not closing:
        pass
    elif status != "ran":
        rec["result"] = "not_run" if status in (
            None, "not_run", "incomplete", "partial") else "failed"
    elif node in module_for_run(run).check_functions:
        # Execute the closing test: re-run the deterministic check and
        # confirm it does not reproduce this finding.
        if node not in check_cache:
            try:
                # Re-run the check belonging to THIS run's survey module.
                check_cache[node] = module_for_run(run).check_functions[node](run)
            except Exception as e:
                check_cache[node] = e
        emitted = check_cache[node]
        if isinstance(emitted, Exception):
            rec["result"] = "failed"
            rec["error"] = f"closing test re-run failed: {emitted}"
        else:
            rec["result"] = "failed" if any(
                f.get("rule") == finding.get("rule")
                and f.get("subject") == finding.get("subject")
                for f in emitted) else "passed"
    elif node in CLOSING_VERIFIERS:
        # A registered verifier can positively confirm closure for a node
        # without a deterministic check.
        try:
            rec["result"] = "passed" if CLOSING_VERIFIERS[node](run, finding) \
                else "failed"
            rec["verifier"] = node
        except Exception as e:
            rec["result"] = "failed"
            rec["error"] = f"closing verifier failed: {e}"
    else:
        # AI-only finding: no deterministic check can verify closure. Only an
        # explicit, validated human disposition resolves it (or marks it not
        # applicable); otherwise a human must review the disappearance.
        disposition = _valid_disposition(run, fid)
        if disposition and disposition["decision"] in _DISPOSITION_RESOLVED:
            rec["result"] = "passed"
            rec["basis"] = "human_disposition"
            rec["disposition"] = disposition
        elif disposition and disposition["decision"] == _DISPOSITION_NOT_APPLICABLE:
            rec["result"] = "not_applicable"
            rec["basis"] = "human_disposition"
            rec["disposition"] = disposition
        else:
            rec["result"] = "requires_review"
            rec["reason"] = ("no deterministic check or registered closing "
                             "verifier backs this finding; an AI-only "
                             "disappearance is not self-resolving")
    store.put(run, "close_test", fid, rec)
    return rec


def _verdict_evidence(verdict: dict) -> list:
    """Evidence IDs cited by a verdict record."""
    ids = []
    for key in ("evidence_for", "evidence_against", "missing", "evidence"):
        ids += verdict.get(key) or []
    return sorted(set(ids))


def _run_descriptor(run_id: str) -> dict:
    """Baseline metadata for one side of the comparison."""
    project = store.get(run_id, "meta", "project") or {}
    approval = store.get(run_id, "meta", "approval") or {}
    done = store.get(run_id, "done", "done") or {}
    offline = bool(store.get(run_id, "meta", "offline"))
    return {"run_id": run_id,
            "api_run_id": _api_run_id(run_id),
            "decision": done.get("decision") or approval.get("decision")
                        or "pending",
            "decided_at": approval.get("timestamp"),
            "manifest_sha256": project.get("evidence_manifest_sha256"),
            "mode": "offline" if offline else "live"}


def _diff_reason(outcome: str, f: dict, closing: dict | None,
                 touched: list, node_check: str) -> str:
    """Human-readable explanation for a finding-diff outcome."""
    if outcome == "still_open":
        return ("The finding is still present in the current run; it has "
                "not been resolved.")
    if outcome == "new":
        return ("This finding first appears in the current run and has no "
                "counterpart in the baseline audit.")
    if outcome == "not_applicable":
        return ("A reviewer recorded a not-applicable disposition for this "
                "AI-only finding; it is reported separately and is not "
                "counted as resolved.")
    if outcome == "unverified":
        return (f"The check that produced this finding "
                f"({node_check}) did not run in the current audit, so its "
                "absence cannot be verified.")
    if outcome == "resolved":
        check = (closing or {}).get("check") or node_check
        return (f"Check '{check}' ran successfully in the current audit, "
                "its closing test passed, and the finding was not "
                "re-emitted; the underlying evidence is unchanged.")
    # requires_review
    if touched:
        return ("The finding disappeared, but the evidence behind it "
                f"changed ({', '.join(touched)}); a human must confirm the "
                "change actually addresses the finding.")
    if (closing or {}).get("result") == "requires_review":
        return ("This is an AI-only finding with no deterministic closing "
                "test; its disappearance cannot be verified automatically "
                "and requires human review.")
    result = (closing or {}).get("result") or "not_run"
    return (f"The finding disappeared, but its closing test did not pass "
            f"(result: {result}); human review is required before it can "
            "be considered resolved.")


def compare(run: str, project: str) -> dict:
    """Compare this run with the previous decided run of the same project.

    A finding that disappears is NOT automatically resolved: it is resolved
    only when its check ran in the new run, its remediation action's closing
    test actually passes, and the underlying evidence files are unchanged.
    Changed/removed evidence, a failed/missing closing test, or an AI-only
    finding with no verifiable closing test means the disappearance needs
    human review.
    """
    prev = store.previous_run(project, run)
    if not prev:
        return {}
    # Findings from different survey methods are not comparable: without
    # this, switching method would make every old finding look resolved.
    if module_for_run(prev).id != module_for_run(run).id:
        return {}
    old, new = store.all_(prev, "finding"), store.all_(run, "finding")
    new_status = store.all_(run, "check_status")
    old_verdicts = store.all_(prev, "verdict")
    new_verdicts = store.all_(run, "verdict")
    old_files = ((store.get(prev, "meta", "project") or {}).get("files") or {})
    new_files = ((store.get(run, "meta", "project") or {}).get("files") or {})
    changed = sorted(n for n in set(old_files) | set(new_files)
                     if old_files.get(n, {}).get("sha256") != new_files.get(n, {}).get("sha256"))
    changed_set = set(changed)
    changed_file_details = []
    for n in changed:
        o, nw = old_files.get(n) or {}, new_files.get(n) or {}
        changed_file_details.append({
            "filename": n,
            "change_type": ("added" if n not in old_files
                            else "removed" if n not in new_files
                            else "modified"),
            "previous_sha256": o.get("sha256"),
            "current_sha256": nw.get("sha256"),
            "previous_bytes": o.get("bytes"),
            "current_bytes": nw.get("bytes")})
    old_actions = store.all_(prev, "action")
    new_actions = store.all_(run, "action")
    verdict_changes = [{"claim": cid, "was": v["verdict"],
                        "now": new_verdicts[cid]["verdict"],
                        "evidence": sorted(set(_verdict_evidence(v)) |
                                           set(_verdict_evidence(new_verdicts[cid]))),
                        "disputed": bool(new_verdicts[cid].get("disputed")),
                        "human_review_required":
                            bool(new_verdicts[cid].get("human_review_required"))}
                       for cid, v in old_verdicts.items()
                       if cid in new_verdicts and new_verdicts[cid]["verdict"] != v["verdict"]]
    done = store.get(prev, "done", "done") or {}

    resolved, still_open, new_items, unverified, requires_review = [], [], [], [], []
    not_applicable_items = []
    action_outcomes, finding_diffs = [], []
    check_cache = {}
    for fid, f in old.items():
        cur = new.get(fid)
        action = new_actions.get(fid) or old_actions.get(fid) or {}
        node_check = _status_key(f.get("node", ""))
        base = {"finding_id": fid, "node": f.get("node", ""),
                "rule": f.get("rule", ""), "subject": f.get("subject", ""),
                "severity": f.get("severity", ""), "message": f["message"],
                "previous_run": prev, "current_run": run if cur else None,
                "previous_finding": f, "current_finding": cur,
                "action_type": action.get("type", ""),
                "action_status": action.get("status", ""),
                "closing_test": action.get("closing_test", "")}
        # Evidence files behind this finding across both runs.
        ev_files = set()
        for ev in f.get("evidence", []):
            ev_files |= _evidence_files(prev, ev)
        if cur is not None:
            for ev in cur.get("evidence", []):
                ev_files |= _evidence_files(run, ev)
        touched_all = sorted(ev_files & changed_set)
        if cur is not None:
            still_open.append(f["message"])
            outcome = {**base, "outcome": "still_open",
                       "evidence": sorted(set(f.get("evidence", [])) |
                                          set(cur.get("evidence", []))),
                       "changed_evidence_files": touched_all,
                       "reason": _diff_reason("still_open", f, None,
                                              touched_all, node_check)}
            finding_diffs.append(outcome)
            action_outcomes.append({"finding_id": fid, "message": f["message"],
                                    "action_type": action.get("type", ""),
                                    "action_status": action.get("status", ""),
                                    "closing_test": action.get("closing_test", ""),
                                    "result": "still_open"})
            continue
        # The finding disappeared — did its check actually run, and is the
        # evidence behind it unchanged?
        if new_status.get(node_check) != "ran":
            unverified.append(f["message"])
            result, closing = "unverified", None
        else:
            # Resolution requires the closing test to actually pass —
            # a recorded closing-test description alone proves nothing.
            closing = _closing_test_result(run, f, action, check_cache)
            if closing["result"] == "not_applicable":
                result = "not_applicable"
            elif touched_all or closing["result"] != "passed":
                result = "requires_review"
            else:
                result = "resolved"
        touched = touched_all
        {"resolved": resolved, "still_open": still_open,
         "new": new_items, "unverified": unverified,
         "requires_review": requires_review,
         "not_applicable": not_applicable_items}[result].append(f["message"])
        finding_diffs.append({**base, "outcome": result,
                              "evidence": sorted(f.get("evidence", [])),
                              "changed_evidence_files": touched,
                              "closing_test_check": node_check,
                              "closing_test_status":
                                  (closing or {}).get("check_status"),
                              "closing_test_result":
                                  (closing or {}).get("result"),
                              "closing_test_basis":
                                  (closing or {}).get("basis"),
                              "reason": _diff_reason(result, f, closing,
                                                     touched, node_check)})
        action_outcomes.append({"finding_id": fid, "message": f["message"],
                                "action_type": action.get("type", ""),
                                "action_status": action.get("status", ""),
                                "closing_test": action.get("closing_test", ""),
                                "result": result,
                                "closing_test_result":
                                    (closing or {}).get("result"),
                                **({"changed_evidence": touched} if touched else {})})
    for i, f in new.items():
        if i not in old:
            new_items.append(f["message"])
            action = new_actions.get(i) or {}
            new_ev_files = set()
            for ev in f.get("evidence", []):
                new_ev_files |= _evidence_files(run, ev)
            new_touched = sorted(new_ev_files & changed_set)
            finding_diffs.append({
                "finding_id": i, "node": f.get("node", ""),
                "rule": f.get("rule", ""), "subject": f.get("subject", ""),
                "severity": f.get("severity", ""), "message": f["message"],
                "outcome": "new", "previous_run": None, "current_run": run,
                "previous_finding": None, "current_finding": f,
                "evidence": sorted(f.get("evidence", [])),
                "changed_evidence_files": new_touched,
                "action_type": action.get("type", ""),
                "action_status": action.get("status", ""),
                "closing_test": action.get("closing_test", ""),
                "reason": _diff_reason("new", f, None, [], "")})
    # Navigation target for each diff: previous-side outcomes open the
    # baseline run's finding; new/still-open outcomes open the current run.
    api_prev, api_cur = _api_run_id(prev), _api_run_id(run)
    for d in finding_diffs:
        target = api_cur if d["outcome"] in ("new", "still_open") else api_prev
        d["link_run"] = target
        d["link_finding"] = d["finding_id"]
    disputed = [cid for cid, v in new_verdicts.items() if v.get("disputed")]
    # Reviewer challenges carried over unresolved also count as disputed.
    disputed += [cid for cid, v in new_verdicts.items()
                 if v.get("human_review_required") and cid not in disputed]
    return {"previous_run": prev,
            "previous_decision": done.get("decision", "unknown"),
            "resolved": resolved,
            "still_open": still_open,
            "new": new_items,
            "unverified": unverified,
            "requires_review": requires_review,
            "not_applicable": not_applicable_items,
            "disputed": disputed,
            "changed_files": changed,
            "changed_file_details": changed_file_details,
            "verdict_changes": verdict_changes,
            "action_outcomes": action_outcomes,
            "finding_diffs": finding_diffs,
            "baseline": {"previous": _run_descriptor(prev),
                         "current": _run_descriptor(run)}}


def collect_report_data(run: str) -> dict:
    """Collect every record the audit report needs, once, for all formats.

    Both the Markdown report (render_markdown) and the PDF report
    (pdf_report.build_pdf) render from this single snapshot so the two
    formats cannot diverge. Reads only the run's stored snapshot; the only
    write is compare()'s designed 'close_test' audit trail.
    """
    project = store.get(run, "meta", "project") or {}
    approval = store.get(run, "meta", "approval") or {"decision": "pending"}
    findings = list(store.all_(run, "finding").values())
    claims, verdicts = store.all_(run, "claim"), store.all_(run, "verdict")
    challenges = store.all_(run, "challenge")
    statuses = store.all_(run, "check_status")
    surveys = store.all_(run, "survey")
    actions = store.all_(run, "action")
    agent_errors = store.all_(run, "agent_error")
    latest_reviews = store.all_(run, "human_review_latest")
    review_events = store.all_(run, "human_review_event")
    evidence_requests = store.all_(run, "evidence_request")
    evidence_manifest = store.get(run, "meta", "evidence_manifest") or {}
    offline = bool(store.get(run, "meta", "offline"))
    runtime = store.get(run, "meta", "runtime") or {}
    backend = runtime.get("backend") or {}
    reliability_data = store.get(run, "meta", "reliability") or {}
    module = module_for_meta(project)

    snapshot = store.get(run, "meta", "rulebook_snapshot")

    if snapshot:
        rb = snapshot["rulebook"]
        rulebook_verification = snapshot["verification"]
    else:
        rb = load_rulebook(module.id)

        rulebook_verification = {
            "verified": False,
            "status": "not_snapshotted",
            "rulebook_sha256": None,
            "problems": [
                "The rulebook verification state was not captured "
                "when this historical audit ran."
            ],
        }
    incomplete = sorted(k for k, v in statuses.items()
                        if v in ("not_run", "incomplete", "partial"))
    status = {"approve": "Approved by reviewer",
              "reject": "REJECTED: not for issue"}.get(
        approval.get("decision"), "DRAFT: awaiting human review")
    if reliability_data.get("degraded"):
        status = "INCOMPLETE EXECUTION — " + status
    comparison = compare(run, project.get("folder", ""))
    return {"run_id": run, "project": project, "approval": approval,
            "findings": findings, "claims": claims, "verdicts": verdicts,
            "challenges": challenges, "statuses": statuses,
            "surveys": surveys, "actions": actions,
            "agent_errors": agent_errors, "rulebook": rb,
            "rulebook_verification": rulebook_verification,
            "module": {"id": module.id, "name": module.display_name,
                       "experimental": module.experimental,
                       "jurisdiction": module.jurisdiction},
            "reliability": reliability_data,
            "incomplete": incomplete, "status_text": status,
            "offline": offline, "runtime": runtime, "backend": backend,
            "latest_reviews": latest_reviews,
            "review_events": review_events,
            "evidence_requests": evidence_requests,
            "evidence_manifest": evidence_manifest,
            "external_context": store.get(run, "meta",
                                          "external_reference_context"),
            "comparison": comparison}


def render_markdown(data: dict) -> str:
    """Render the collected report data as the audit_report.md text."""
    run = data["run_id"]
    project = data["project"]
    approval = data["approval"]
    findings = data["findings"]
    claims, verdicts = data["claims"], data["verdicts"]
    challenges = data["challenges"]
    statuses = data["statuses"]
    surveys = data["surveys"]
    actions = data["actions"]
    agent_errors = data["agent_errors"]
    latest_reviews = data["latest_reviews"]
    review_events = data["review_events"]
    evidence_requests = data["evidence_requests"]
    offline = data["offline"]
    backend = data["backend"]
    rb = data["rulebook"]
    incomplete = data["incomplete"]
    status = data["status_text"]
    lines = [f"# FieldProof evidence audit: {project.get('name', run)}", "",
             f"**Status:** {status}", f"Run `{run}`",
             f"**Execution mode:** {'offline — scripted placeholders, not AI judgement' if offline else 'live'}",
             f"**Backend:** {backend.get('version', 'unknown')} "
             f"(`{backend.get('build_sha', 'unknown')}`)",
             f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}", ""]
    if incomplete:
        lines += ["> **INCOMPLETE AUDIT** — these stages did not finish cleanly: "
                  + ", ".join(incomplete) + ". Do not treat this report as a pass.", ""]
    if offline:
        lines += ["> OFFLINE MODE: agent text and verdicts are scripted placeholders, "
                  "not AI judgement.", ""]

    lines += ["## 1. Project information", "",
              f"- Folder: `{project.get('folder', '')}`",
              f"- Location: {project.get('lat', '?')}, {project.get('lon', '?')}",
              f"- Assessment date: {project.get('as_of', 'today')}",
              f"- Required seasons: {', '.join(project.get('required_seasons') or ['not declared'])}",
              ""]
    lines += ["## 2. Audit scope", "",
              f"- Jurisdiction: {config.JURISDICTION}",
              "- Survey type: night-time bat walkover (NBW)"
              if not data["module"]["experimental"] else
              f"- Survey type: {data['module']['name']} — PROTOTYPE MODULE, not "
              "professionally validated",
              "- Product role: evidence audit — not a regulatory certification or "
              "ecological sign-off.", ""]
    g = rb.get("meta", {})
    guidance = g.get("guidance", {})
    lines += ["## 3. Guidance and rulebook", "",
              f"- {guidance.get('organization')}: \"{guidance.get('document')}\", edition "
              f"{guidance.get('edition')}, amended {guidance.get('amendment_date')}",
              f"- Rulebook: {g.get('name', 'rules.yaml')}"]
    verification = data["rulebook_verification"]
    lines += [
        f"- Professional verification status: "
        f"**{verification['status']}**",
        f"- Rulebook SHA-256: "
        f"`{verification['rulebook_sha256'] or 'not recorded'}`",
        "",
    ]
    if not verification["verified"]:
        lines += [
            "> METHODOLOGY NOT PROFESSIONALLY VERIFIED. "
            "This report is an evidence audit and must not be "
            "represented as a professionally validated assessment.",
            "",
        ]
    verified_by = (g.get("verified_by")
                   or "none — internal heuristics are labelled per rule")
    lines += [
        f"- Verified by: {verified_by}",
        "- Rules sourced to 'FieldProof' are internal numerical heuristics, "
        "not official guidance thresholds.", ""]

    lines += ["## 4. Input file inventory", ""]
    for name, info in sorted((project.get("files") or {}).items()):
        lines.append(f"- `{name}` — sha256 `{info['sha256'][:16]}…` ({info.get('bytes', 0)} bytes)")
    if project.get("evidence_manifest_sha256"):
        lines.append(f"- Evidence manifest sha256: `{project['evidence_manifest_sha256']}`")
    for w in project.get("ingest_warnings") or []:
        lines.append(f"- ! {w}")
    lines += [""]

    lines += ["## 5. Extraction and execution status", ""]
    for k in ("ingestion", "intake", "claim_audit", "adversarial_review",
              "remediation", "approval"):
        if k in statuses:
            lines.append(f"- {k}: **{statuses[k]}**")
    for k, v in sorted(statuses.items()):
        if "_check" in k or "_explanation" in k:
            lines.append(f"- {k}: **{v}**")
    if agent_errors:
        lines += ["", "### Agent execution failures", ""]
        for name, err in sorted(agent_errors.items()):
            lines.append(f"- `{name}`: {err.get('error', '?')} "
                         f"({err.get('attempts', '?')} attempt(s))")
    reliability_data = data.get("reliability") or {}
    if reliability_data:
        lines += ["", "### Provider and execution reliability", "",
                  f"- Execution status: **{reliability_data.get('execution_status', 'unknown')}**",
                  f"- Provider circuit: **{(reliability_data.get('provider_circuit') or {}).get('state', 'unknown')}**",
                  f"- Agent failures: {reliability_data.get('agent_failure_count', 0)}",
                  f"- Agents skipped: {reliability_data.get('agent_skipped_count', 0)}",
                  f"- Tool failures: {reliability_data.get('tool_failure_count', 0)}",
                  f"- Workflow stage failures: {reliability_data.get('stage_failure_count', 0)}",
                  f"- Retry attempts: {reliability_data.get('agent_retry_count', 0)}",
                  f"- Incomplete stages: {reliability_data.get('incomplete_stage_count', 0)}"]
        for reason in reliability_data.get("degradation_reasons", []):
            lines.append(f"- Degradation reason: `{reason}`")
        if reliability_data.get("degraded"):
            lines += ["", "> **SAFE DEGRADATION:** This execution is partial. "
                      "Do not treat missing AI assessments as passed or supported."]
    lines += [""]

    lines += ["## 6. Survey event summary", ""]
    if not surveys:
        lines.append("- No survey events on record.")
    for s in surveys.values():
        if data["module"]["experimental"]:
            lines.append(f"- `{s['id']}` {s.get('survey_date', '?')}: "
                         f"{s.get('surveyor') or 'surveyor not recorded'}, "
                         f"{s.get('method') or 'method not recorded'}")
            continue
        lines.append(f"- `{s['id']}` {s.get('survey_date', '?')} ({s.get('timezone', 'Europe/London')}): "
                     f"arrival {s.get('arrival_time') or '—'}, stationary "
                     f"{s.get('stationary_observation_start') or '—'}, walk "
                     f"{s.get('walk_start') or '—'}–{s.get('walk_end') or '—'}")
    lines += [""]

    lines += ["## 7. Claim assessments", ""]
    if not claims:
        lines += ["**No claims were extracted — this audit is INCOMPLETE, not a pass.**", ""]
        notes = project.get("report_notes") or {}
        rejected = notes.get("claims_rejected") or []
        if rejected:
            lines += [
                f"Intake proposed {notes.get('claims_proposed', len(rejected))} "
                "claim(s); every quote failed verbatim validation against the "
                "cited source text, so none could be audited. To get claim-level "
                "results, the report needs clear declarative sentences that can "
                "be quoted exactly (or re-run in offline mode). Examples of "
                "rejected quotes:", ""]
            for r in rejected[:5]:
                lines.append(f"- “{(r.get('quote') or '')[:120]}”")
            lines.append("")
    for cid, c in claims.items():
        v = verdicts.get(cid, {"verdict": "cannot_assess", "reasoning": "Not audited"})
        loc = c.get("source_locator") or (
            f"page {c['page']}" if c.get("page") else "unknown location")
        lines += ["", f"### {cid} ({loc}): {v['verdict'].replace('_', ' ')}"
                  + (" (DISPUTED)" if v.get("disputed") else "")
                  + (" (HUMAN REVIEW REQUIRED)" if v.get("human_review_required") else ""),
                  f"> {c['quote']}", "", v.get("reasoning", "")]
        for key in ("evidence_for", "evidence_against", "missing"):
            if v.get(key):
                lines.append(f"- {key.replace('_', ' ')}: {', '.join(v[key])}")
        if v.get("safer_wording"):
            lines.append(f"- supportable wording: {v['safer_wording']}")

    lines += ["", "## 8. Deterministic findings", ""]
    if not findings:
        lines.append("None.")
    for f in findings:
        lines.append(f"\n**{f['id']}** [{f['status']}] **{f['severity']}** — {f['message']}")
        lines.append(f"- rule: `{f['rule']}` · node: {f['node']} · subject: {f['subject']}")
        for ev in f.get("evidence", []):
            lines.append(f"- evidence: {_describe(run, ev)}")

    lines += ["", "## 9. Adversarial challenges", ""]
    if not challenges:
        lines.append("None.")
    for ch in challenges.values():
        lines.append(f"- {ch['claim_id']} round {ch['round']} "
                     f"({ch.get('challenge_reason') or 'challenge'}): {ch.get('question', '')} "
                     f"[{', '.join(ch.get('evidence_ids', []))}]")

    lines += ["", "## 10. Recommended remediation", ""]
    if not actions:
        lines.append("None.")
    for fid, a in actions.items():
        lines.append(f"- **{a.get('priority', '?')}** [{a.get('type', '?')}] {a.get('description', '')} "
                     f"(closes when: {a.get('closing_test', '—')})")
    if actions:
        counts = {}
        for a in actions.values():
            t = a.get("type", "?")
            counts[t] = counts.get(t, 0) + 1
        lines += ["", "What is needed to close these findings:"]
        for t, n in sorted(counts.items()):
            lines.append(f"- {t}: {n} action(s)")

    lines += ["", "## 11. Human reviewer decision", ""]
    if approval.get("reviewer") or approval.get("decision") != "pending":
        lines.append(f"- Decision: **{approval.get('decision')}** by {approval.get('reviewer') or '—'} "
                     f"at {approval.get('timestamp') or '—'}")
        if approval.get("comment"):
            lines.append(f"- Comment: {approval['comment']}")
        lines.append(f"- Evidence-review acknowledgement: "
                     f"{'yes' if approval.get('evidence_review_acknowledged') else 'no'}")
    else:
        lines.append("Pending — this is a draft, not an approved audit.")

    lines += ["", "## 12. Human finding reviews and evidence requests", ""]
    if not latest_reviews and not evidence_requests:
        lines.append("No human finding reviews or evidence requests recorded.")
    if latest_reviews:
        lines += ["Latest reviewer decision per finding "
                  "(roles are self-declared, not verified):", ""]
        for fid, e in sorted(latest_reviews.items()):
            role = e.get("declared_role") or "role not declared"
            lines.append(f"- `{fid}`: **{e.get('decision')}** by "
                         f"{e.get('reviewer')} ({role}) at "
                         f"{e.get('timestamp') or '—'}")
            if e.get("rationale"):
                lines.append(f"  - rationale: {e['rationale']}")
            for ev in e.get("evidence_ids") or []:
                lines.append(f"  - evidence: {_describe(run, ev)}")
    if review_events:
        lines += ["", f"Review event history: {len(review_events)} event(s) "
                      "(append-only; earlier decisions are preserved)."]
    if evidence_requests:
        lines += ["", "Evidence requests:", ""]
        for r in sorted(evidence_requests.values(),
                        key=lambda r: r.get("created_at", "")):
            status = r.get("status", "open")
            lines.append(f"- `{r.get('id', '?')}` [{status}] "
                         f"{r.get('request_type', 'other')} for finding "
                         f"`{r.get('finding_id', '?')}` — "
                         f"{r.get('description', '')} "
                         f"(requested by {r.get('reviewer', '—')})")
            if status == "fulfilled":
                lines.append(f"  - fulfilled by {r.get('fulfilled_by', '—')} "
                             f"at {r.get('fulfilled_at', '—')} from run "
                             f"`{r.get('submission_run_id', '—')}` with "
                             f"evidence {', '.join(r.get('evidence_ids') or [])}")
    unreviewed = [f["id"] for f in findings if f["id"] not in latest_reviews]
    lines.append("")
    lines.append(f"Findings without a human review decision: "
                 f"{len(unreviewed)}"
                 + (f" ({', '.join(unreviewed)})" if unreviewed else ""))
    lines.append("Finding-level reviews never approve the audit itself; "
                 "whole-audit approval is recorded separately.")

    ext = data.get("external_context") or {}
    lines += ["", "## 13. External biodiversity reference context", ""]
    if not ext:
        lines.append("No external reference context was captured for this run.")
    elif ext.get("status") != "captured":
        lines.append("External reference lookup was unavailable at ingest "
                     "time; no third-party records were used.")
    else:
        lines.append(f"- Captured: {ext.get('captured_at', '—')}")
        lines.append(f"- Reference DB: `{(ext.get('db') or {}).get('path', '—')}` "
                     f"sha256 `{(ext.get('db') or {}).get('sha256', '—')[:16]}…`")
        centre = ext.get("project_centre") or {}
        lines.append(f"- Spatial scope: {ext.get('filters', {}).get('radius_km', '—')} km "
                     f"around {centre.get('lat', '—')}, {centre.get('lon', '—')}")
        lines.append(f"- Species queried: {', '.join(ext.get('species_queried') or []) or '—'}")
        lines.append(f"- Datasets used: {', '.join(ext.get('datasets_used') or []) or '—'}")
        lines.append(f"- Reference records matched: {ext.get('records_matched', 0)}")
        counts = ext.get("species_match_counts") or {}
        if counts:
            lines.append("- Matches per species: " +
                         ", ".join(f"{k}: {v}" for k, v in sorted(counts.items())))
        ids = ext.get("external_context_ids") or []
        if ids:
            lines.append(f"- External context record IDs: {', '.join(ids[:25])}"
                         + (f" (+{len(ids) - 25} more)" if len(ids) > 25 else ""))
        lines.append("- These are third-party reference records — context "
                     "only, never project survey evidence, and absence of a "
                     "match is not evidence of absence.")
    for lim in ext.get("limitations") or []:
        lines.append(f"- Limitation: {lim}")

    if diff := data["comparison"]:
        lines += ["", f"## 14. Re-audit comparison (vs run {diff['previous_run']}, "
                  f"previous decision: {diff['previous_decision']})", ""]
        for key, label in (("resolved", "Resolved"), ("still_open", "Still open"),
                           ("new", "New"), ("unverified", "Unverified"),
                           ("requires_review", "Requires review"),
                           ("not_applicable", "Not applicable"),
                           ("disputed", "Disputed")):
            items = diff[key]
            lines.append(f"- {label}: {len(items)}")
            lines += [f"  - {m if isinstance(m, str) else m}" for m in items]
        if diff["changed_files"]:
            lines.append(f"- Changed source files: {', '.join(diff['changed_files'])}")
        details = diff.get("finding_diffs", [])
        if details:
            lines += ["", "### Finding-by-finding comparison", ""]
            for item in details:
                outcome = item.get("outcome", "unknown")
                fid = item.get("finding_id", "?")
                severity = item.get("severity", "?")
                message = item.get("message", "")
                lines.append(
                    f"- **{outcome.upper()}** — `{fid}` "
                    f"[{severity}] — {message}")
                if item.get("action_type"):
                    lines.append(
                        f"  - Remediation: {item['action_type']} "
                        f"({item.get('action_status') or 'not recorded'})")
                if item.get("closing_test"):
                    lines.append(
                        f"  - Closing test: {item['closing_test']}")
                if item.get("closing_test_result"):
                    lines.append(
                        f"  - Closing-test result: "
                        f"{item['closing_test_result']}")
                if item.get("changed_evidence_files"):
                    lines.append(
                        f"  - Changed evidence: "
                        f"{', '.join(item['changed_evidence_files'])}")
        for vc in diff["verdict_changes"]:
            lines.append(f"- Verdict change {vc['claim']}: {vc['was']} -> {vc['now']}")
        outcomes = [o for o in diff.get("action_outcomes", [])
                    if o["result"] != "still_open"]
        if outcomes:
            lines += ["", "Re-audit action outcomes:"]
            for o in outcomes:
                extra = f" (evidence changed: {', '.join(o['changed_evidence'])})" \
                    if o.get("changed_evidence") else ""
                ctr = o.get("closing_test_result")
                extra += f" (closing test: {ctr})" if ctr else ""
                lines.append(f"- {o['result']}: {o['message']} "
                             f"[action: {o.get('action_type') or '—'}, "
                             f"closing test: {o.get('closing_test') or '—'}]{extra}")

    lines += ["", "## 15. Limitations and disclaimers", "",
              "- This is an evidence audit of submitted documents, not a scientific "
              "certification, regulatory approval or ecological sign-off.",
              "- Deterministic checks verify documentation completeness, internal "
              "consistency and geometry; they cannot judge ecological adequacy.",
              "- Agent verdicts are model output reviewed by a human; offline mode "
              "uses scripted placeholders.",
              "- Absence of records is not evidence of absence. Non-detections apply "
              "only to the surveyed periods and routes described.",
              "- Species identifications are taken from the submitted records; a "
              "taxonomy match never proves a field identification.",
              "- Sensitive species location data should not be exported publicly.", ""]

    if config.MODEL:
        lines.append(f"Model: `{config.MODEL}`" + (" (offline)" if offline else " (live)"))
    return "\n".join(lines) + "\n"


def build(run: str) -> str:
    """Write audit_report.md for a run and return its path (unchanged API)."""
    data = collect_report_data(run)
    out = config.OUTPUT / run
    out.mkdir(parents=True, exist_ok=True)
    path = out / "audit_report.md"
    path.write_text(render_markdown(data), encoding="utf-8")
    return str(path)
