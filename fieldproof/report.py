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
        return f"{doc.get('source_file', 'report')} — {doc.get('locator', 'page ' + str(doc.get('page')))}"
    if kind in ("observation", "survey"):
        return (f"{doc.get('source_file', kind + 's.csv')} — row {doc.get('source_row', '?')} "
                f"({doc.get('source_id') or doc.get('id')})")
    if kind == "geojson":
        return f"{doc.get('file', evid)}"
    return evid


def compare(run: str, project: str) -> dict:
    prev = store.previous_run(project, run)
    if not prev:
        return {}
    old, new = store.all_(prev, "finding"), store.all_(run, "finding")
    old_status = store.all_(prev, "check_status")
    new_status = store.all_(run, "check_status")
    old_node = {f["node"] for f in old.values()}
    gone = [f for i, f in old.items() if i not in new]
    old_verdicts = store.all_(prev, "verdict")
    new_verdicts = store.all_(run, "verdict")
    old_files = ((store.get(prev, "meta", "project") or {}).get("files") or {})
    new_files = ((store.get(run, "meta", "project") or {}).get("files") or {})
    changed = sorted(n for n in set(old_files) | set(new_files)
                     if old_files.get(n, {}).get("sha256") != new_files.get(n, {}).get("sha256"))
    verdict_changes = [{"claim": cid, "was": v["verdict"], "now": new_verdicts[cid]["verdict"]}
                       for cid, v in old_verdicts.items()
                       if cid in new_verdicts and new_verdicts[cid]["verdict"] != v["verdict"]]
    done = store.get(prev, "done", "done") or {}
    return {"previous_run": prev,
            "previous_decision": done.get("decision", "unknown"),
            "resolved": [f["message"] for f in gone
                         if new_status.get(f"{f['node']}_check") == "ran"],
            "unverified": [f["message"] for f in gone
                           if new_status.get(f"{f['node']}_check") != "ran"],
            "new": [f["message"] for i, f in new.items() if i not in old],
            "still_open": [f["message"] for i, f in new.items() if i in old],
            "disputed": [cid for cid, v in new_verdicts.items() if v.get("disputed")],
            "changed_files": changed,
            "verdict_changes": verdict_changes}


def build(run: str) -> str:
    project = store.get(run, "meta", "project") or {}
    approval = store.get(run, "meta", "approval") or {"decision": "pending"}
    findings = list(store.all_(run, "finding").values())
    claims, verdicts = store.all_(run, "claim"), store.all_(run, "verdict")
    challenges = store.all_(run, "challenge")
    statuses = store.all_(run, "check_status")
    offline = bool(store.get(run, "meta", "offline"))
    rb = checks.rulebook()

    incomplete = [k for k, v in statuses.items()
                  if v in ("not_run", "incomplete", "partial")]
    status = {"approve": "Approved by reviewer", "reject": "REJECTED: not for issue"}.get(
        approval.get("decision"), "DRAFT: awaiting human review")
    lines = [f"# FieldProof evidence audit: {project.get('name', run)}", "",
             f"**Status:** {status}", f"Run `{run}`",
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
    g = rb.get("meta", {}).get("guidance", {})
    lines += ["## 3. Guidance and rulebook", "",
              f"- {g.get('organization')}: \"{g.get('document')}\", edition "
              f"{g.get('edition')}, amended {g.get('amendment_date')}",
              f"- Rulebook: {rb.get('meta', {}).get('name', 'rules.yaml')} "
              f"(verified_by: {rb.get('meta', {}).get('verified_by')})", ""]

    lines += ["## 4. Input file inventory", ""]
    for name, info in sorted((project.get("files") or {}).items()):
        lines.append(f"- `{name}` — sha256 `{info['sha256'][:16]}…` ({info.get('bytes', 0)} bytes)")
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
    for cid, c in claims.items():
        v = verdicts.get(cid, {"verdict": "cannot_assess", "reasoning": "Not audited"})
        lines += ["", f"### {cid} (page {c.get('page')}): {v['verdict'].replace('_', ' ')}"
                  + (" (DISPUTED)" if v.get("disputed") else ""),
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
                           ("disputed", "Disputed")):
            items = diff[key]
            lines.append(f"- {label}: {len(items)}")
            lines += [f"  - {m if isinstance(m, str) else m}" for m in items]
        if diff["changed_files"]:
            lines.append(f"- Changed source files: {', '.join(diff['changed_files'])}")
        for vc in diff["verdict_changes"]:
            lines.append(f"- Verdict change {vc['claim']}: {vc['was']} -> {vc['now']}")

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
