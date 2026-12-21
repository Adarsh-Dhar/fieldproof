"""Build the audit report from stored records, including re-audit comparison."""
from . import config, store


def compare(run: str, project: str) -> dict:
    prev = store.previous_run(project, run)
    if not prev:
        return {}
    old, new = store.all_(prev, "finding"), store.all_(run, "finding")
    failed_now = {k for k, v in store.all_(run, "check_status").items() if v != "ran"}
    gone = [f for i, f in old.items() if i not in new]
    return {"previous_run": prev,
            "resolved": [f["message"] for f in gone if f["node"] not in failed_now],
            "unverified": [f["message"] for f in gone if f["node"] in failed_now],
            "new": [f["message"] for i, f in new.items() if i not in old],
            "still_open": [f["message"] for i, f in new.items() if i in old]}


def build(run: str) -> str:
    project = store.get(run, "meta", "project")
    approval = store.get(run, "meta", "approval") or {"decision": "pending"}
    findings = store.all_(run, "finding").values()
    claims, verdicts = store.all_(run, "claim"), store.all_(run, "verdict")
    status = {"approve": "Approved by reviewer", "reject": "REJECTED: not for issue"}.get(
        approval["decision"], "DRAFT: awaiting human review")
    lines = [f"# Evidence audit: {project['name']}", "", f"**Status:** {status}", f"Run `{run}`", ""]
    if store.get(run, "meta", "offline"):
        lines += ["> OFFLINE MODE: agent text and verdicts are scripted placeholders, not AI judgement.", ""]
    lines += [f"- Check `{k}`: **{v.upper()}**" for k, v in store.all_(run, "check_status").items()]
    lines += ["", "## Claims"]
    for cid, c in claims.items():
        v = verdicts.get(cid, {"verdict": "cannot_assess", "reasoning": "Not audited"})
        lines += ["", f"### {cid} (page {c['page']}): {v['verdict'].replace('_', ' ')}"
                  + (" (DISPUTED)" if v.get("disputed") else ""), f"> {c['quote']}", "", v["reasoning"]]
        for key in ("evidence_for", "evidence_against", "missing"):
            if v.get(key):
                lines.append(f"- {key.replace('_', ' ')}: {', '.join(v[key])}")
        if v.get("safer_wording"):
            lines.append(f"- supportable wording: {v['safer_wording']}")
    if not claims:
        lines.append("No claims were extracted. This is NOT a pass.")
    lines += ["", "## Findings"]
    lines += [f"- `{f['id']}` **{f['severity']}** [{f['status']}] {f['message']}" for f in findings] or ["None."]
    lines += ["", "## Explanations"]
    lines += [f"- {k}: {v['summary']}" for k, v in store.all_(run, "explanation").items()]
    lines += ["", "## Actions"]
    lines += [f"- **{a['priority']}** {a['description']} (closes when: {a['closing_test']})"
              for a in store.all_(run, "action").values()] or ["None."]
    if diff := compare(run, project["folder"]):
        lines += ["", f"## Changes since run {diff['previous_run']}"]
        for key in ("resolved", "unverified", "new", "still_open"):
            lines += [f"- {key}: {m}" for m in diff[key]]
    if approval.get("reviewer"):
        lines += ["", f"Reviewer: {approval['reviewer']}. {approval.get('comment', '')}"]
    out = config.OUTPUT / run
    out.mkdir(parents=True, exist_ok=True)
    (out / "audit_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(out / "audit_report.md")
