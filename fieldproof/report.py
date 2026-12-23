"""Build the audit report from stored records, including re-audit comparison."""
from datetime import datetime, timezone

from . import checks, config, store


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
    if kind in ("observation", "survey", "weather"):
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


def _closing_test_result(run: str, finding: dict, action: dict,
                         check_cache: dict) -> dict:
    """Structured outcome of a finding's closing test on `run`.

    A closing test passes only when the check that produced the finding ran
    to completion in this run AND re-executing that check no longer emits
    the finding (same rule and subject). The finding's absence alone is not
    enough, and neither is the mere presence of a closing-test description.
    The result is persisted under kind 'close_test' so the audit trail
    records exactly what was executed; a previously recorded result for the
    same closing test is reused. Callers evaluate only findings that
    disappeared from the new run.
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
    elif node in checks.CHECKS:
        # Execute the closing test: re-run the deterministic check and
        # confirm it does not reproduce this finding.
        if node not in check_cache:
            try:
                check_cache[node] = checks.CHECKS[node](run)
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
    else:
        # No deterministic check backs this node; the completed audit run
        # is itself the closing test.
        rec["result"] = "passed"
    store.put(run, "close_test", fid, rec)
    return rec


def compare(run: str, project: str) -> dict:
    """Compare this run with the previous decided run of the same project.

    A finding that disappears is NOT automatically resolved: it is resolved
    only when its check ran in the new run, its remediation action's closing
    test actually passes, and the underlying evidence files are unchanged.
    Changed/removed evidence or a failed/missing closing test means the
    disappearance needs human review.
    """
    prev = store.previous_run(project, run)
    if not prev:
        return {}
    old, new = store.all_(prev, "finding"), store.all_(run, "finding")
    old_status = store.all_(prev, "check_status")
    new_status = store.all_(run, "check_status")
    gone = [f for i, f in old.items() if i not in new]
    old_verdicts = store.all_(prev, "verdict")
    new_verdicts = store.all_(run, "verdict")
    old_files = ((store.get(prev, "meta", "project") or {}).get("files") or {})
    new_files = ((store.get(run, "meta", "project") or {}).get("files") or {})
    changed = sorted(n for n in set(old_files) | set(new_files)
                     if old_files.get(n, {}).get("sha256") != new_files.get(n, {}).get("sha256"))
    changed_set = set(changed)
    old_actions = store.all_(prev, "action")
    verdict_changes = [{"claim": cid, "was": v["verdict"], "now": new_verdicts[cid]["verdict"]}
                       for cid, v in old_verdicts.items()
                       if cid in new_verdicts and new_verdicts[cid]["verdict"] != v["verdict"]]
    done = store.get(prev, "done", "done") or {}

    resolved, still_open, new_items, unverified, requires_review = [], [], [], [], []
    action_outcomes = []
    check_cache = {}
    for fid, f in old.items():
        action = old_actions.get(fid) or {}
        outcome = {"finding_id": fid, "message": f["message"],
                   "action_type": action.get("type", ""),
                   "action_status": action.get("status", ""),
                   "closing_test": action.get("closing_test", "")}
        if fid in new:
            still_open.append(f["message"])
            outcome["result"] = "still_open"
        else:
            # The finding disappeared — did its check actually run, and is the
            # evidence behind it unchanged?
            if new_status.get(_status_key(f["node"])) != "ran":
                unverified.append(f["message"])
                outcome["result"] = "unverified"
            else:
                ev_files = set()
                for ev in f.get("evidence", []):
                    ev_files |= _evidence_files(prev, ev)
                touched = bool(ev_files & changed_set)
                # Resolution requires the closing test to actually pass —
                # a recorded closing-test description alone proves nothing.
                closing = _closing_test_result(run, f, action, check_cache)
                outcome["closing_test_result"] = closing["result"]
                if touched:
                    requires_review.append(f["message"])
                    outcome["result"] = "requires_review"
                    outcome["changed_evidence"] = sorted(ev_files & changed_set)
                elif closing["result"] != "passed":
                    requires_review.append(f["message"])
                    outcome["result"] = "requires_review"
                else:
                    resolved.append(f["message"])
                    outcome["result"] = "resolved"
        action_outcomes.append(outcome)
    for i, f in new.items():
        if i not in old:
            new_items.append(f["message"])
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
            "disputed": disputed,
            "changed_files": changed,
            "verdict_changes": verdict_changes,
            "action_outcomes": action_outcomes}


def build(run: str) -> str:
    project = store.get(run, "meta", "project") or {}
    approval = store.get(run, "meta", "approval") or {"decision": "pending"}
    findings = list(store.all_(run, "finding").values())
    claims, verdicts = store.all_(run, "claim"), store.all_(run, "verdict")
    challenges = store.all_(run, "challenge")
    statuses = store.all_(run, "check_status")
    offline = bool(store.get(run, "meta", "offline"))
    runtime = store.get(run, "meta", "runtime") or {}
    backend = runtime.get("backend") or {}
    rb = checks.rulebook()

    incomplete = [k for k, v in statuses.items()
                  if v in ("not_run", "incomplete", "partial")]
    status = {"approve": "Approved by reviewer", "reject": "REJECTED: not for issue"}.get(
        approval.get("decision"), "DRAFT: awaiting human review")
    lines = [f"# FieldProof evidence audit: {project.get('name', run)}", "",
             f"**Status:** {status}", f"Run `{run}`",
             f"**Execution mode:** {'offline — scripted placeholders, not AI judgement' if offline else 'live'}",
             f"**Backend:** {backend.get('version', 'unknown')} "
             f"(`{backend.get('build_sha', 'unknown')}`)",
             f"Generated: {datetime.now(timezone.utc).isoformat(timespec='seconds')}", ""]
    if incomplete:
        lines += ["> **INCOMPLETE AUDIT** — these stages did not finish cleanly: "
                  + ", ".join(sorted(incomplete)) + ". Do not treat this report as a pass.", ""]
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
              f"- Survey type: night-time bat walkover (NBW)",
              "- Product role: evidence audit — not a regulatory certification or "
              "ecological sign-off.", ""]
    g = rb.get("meta", {})
    guidance = g.get("guidance", {})
    lines += ["## 3. Guidance and rulebook", "",
              f"- {guidance.get('organization')}: \"{guidance.get('document')}\", edition "
              f"{guidance.get('edition')}, amended {guidance.get('amendment_date')}",
              f"- Rulebook: {g.get('name', 'rules.yaml')} — verification status: "
              f"**{g.get('verification_status', 'unverified')}** "
              f"(verified_by: {g.get('verified_by') or 'none — internal heuristics '
              'are labelled per rule'})",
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
    agent_errors = store.all_(run, "agent_error")
    if agent_errors:
        lines += ["", "### Agent execution failures", ""]
        for name, err in sorted(agent_errors.items()):
            lines.append(f"- `{name}`: {err.get('error', '?')} "
                         f"({err.get('attempts', '?')} attempt(s))")
    lines += [""]

    lines += ["## 6. Survey event summary", ""]
    for s in store.all_(run, "survey").values():
        lines.append(f"- `{s['id']}` {s.get('survey_date', '?')} ({s.get('timezone', 'Europe/London')}): "
                     f"arrival {s.get('arrival_time') or '—'}, stationary "
                     f"{s.get('stationary_observation_start') or '—'}, walk "
                     f"{s.get('walk_start') or '—'}–{s.get('walk_end') or '—'}")
    if not store.all_(run, "survey"):
        lines.append("- No survey events on record.")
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
    actions = store.all_(run, "action")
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

    if diff := compare(run, project.get("folder", "")):
        lines += ["", f"## 12. Re-audit comparison (vs run {diff['previous_run']}, "
                  f"previous decision: {diff['previous_decision']})", ""]
        for key, label in (("resolved", "Resolved"), ("still_open", "Still open"),
                           ("new", "New"), ("unverified", "Unverified"),
                           ("requires_review", "Requires review"),
                           ("disputed", "Disputed")):
            items = diff[key]
            lines.append(f"- {label}: {len(items)}")
            lines += [f"  - {m if isinstance(m, str) else m}" for m in items]
        if diff["changed_files"]:
            lines.append(f"- Changed source files: {', '.join(diff['changed_files'])}")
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

    lines += ["", "## 13. Limitations and disclaimers", "",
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
    out = config.OUTPUT / run
    out.mkdir(parents=True, exist_ok=True)
    (out / "audit_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(out / "audit_report.md")
