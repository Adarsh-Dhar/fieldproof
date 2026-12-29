"""Evidence Traceability graph for a run snapshot.

Assembles every citable artefact in an audit run — source files, report
pages, tabular records, GeoJSON layers/features, claims, findings,
challenges, reviews and actions — into a node/edge graph so a reviewer can
trace any statement back to the exact file, row and hash it came from,
and so broken citations (e.g. a record pointing at a survey that was never
submitted) are surfaced instead of hidden.

Read-only: everything comes from the run's stored documents.
"""
import re

from . import geo_privacy, store

GEO_LAYERS = ("boundary", "habitats", "planned_route", "survey_tracks")
_LAYER_REF = re.compile(
    r"^(boundary|report_boundary|habitats|planned_route|survey_tracks)"
    r"(?:\[(\d+)\])?$")
_CLAIM_REF = re.compile(r"\bC\d{2,}\b")
_REASONING_EVIDENCE_REF = re.compile(r"\b(?:OBS|SV)-\d+\b")


def _node(id_, kind, label, **fields):
    return {"id": id_, "kind": kind, "label": label, **fields}


def _link(src, dst, rel, **fields):
    return {"from": src, "to": dst, "rel": rel, **fields}


def _file_node(path: str, sha: str = "", **fields):
    return _node(f"file:{path}", "file", path,
                 sha256=sha, **fields)


def build_trace(run: str, precise_locations: bool = True) -> dict:
    meta = store.get(run, "meta", "project") or {}
    manifest = store.get(run, "meta", "evidence_manifest") or {}
    files = manifest.get("files") or {}
    geo = store.get(run, "meta", "geo") or {}

    claims = store.all_(run, "claim")
    verdicts = store.all_(run, "verdict")
    findings = store.all_(run, "finding")
    pages = store.all_(run, "page")
    observations = store.all_(run, "observation")
    surveys = store.all_(run, "survey")
    weather = store.all_(run, "weather")
    geo_evidence = {k: v for k, v in store.all_(run, "evidence").items()
                    if str(k).startswith("GEO-")}
    reviews = store.all_(run, "review")
    challenges = store.all_(run, "challenge")
    actions = store.all_(run, "action")
    # Human review workbench records — deliberately separate kinds from the
    # AI adversarial 'review' records above.
    human_reviews = store.all_(run, "human_review_event")
    evidence_requests = store.all_(run, "evidence_request")
    request_events = store.all_(run, "evidence_request_event")

    nodes: dict[str, dict] = {}
    links: list[dict] = []

    def add(n):
        nodes[n["id"]] = n
        return n["id"]

    def link(src, dst, rel, **kw):
        # dst may be unresolved on purpose — those become dangling refs.
        # src existence is verified once all nodes are built (links can be
        # emitted before the target node kind is processed).
        if dst is not None:
            links.append(_link(src, dst, rel, **kw))

    # ---- source files -------------------------------------------------
    for path, info in files.items():
        add(_file_node(path, (info or {}).get("sha256", ""),
                       bytes_=(info or {}).get("bytes")))

    def record_file(rec) -> str | None:
        """Node id of the file a record was ingested from, if known."""
        src = rec.get("source_file")
        return f"file:{src}" if src in files else None

    def hash_ok(rec) -> bool | None:
        """True when the record's stored hash matches the manifest entry."""
        src = rec.get("source_file")
        if not src or src not in files:
            return None
        want = files[src].get("sha256")
        got = rec.get("file_sha256")
        return bool(want and got and want == got)

    # ---- report pages -------------------------------------------------
    for pid, p in pages.items():
        add(_node(pid, "page", f"{p.get('source_file') or 'report'} · page {p.get('page')}",
                  page=p.get("page"), locator=p.get("locator"),
                  doc_kind=p.get("doc_kind"),
                  source_file=p.get("source_file"),
                  file_sha256=p.get("file_sha256"),
                  unreadable=bool(p.get("unreadable"))))
        fid = record_file(p)
        if fid:
            link(pid, fid, "stored_in")

    # ---- tabular records ----------------------------------------------
    module_docs = tuple((k, store.all_(run, k)) for k in (
        "pond", "sample", "lab_result", "refuge", "refuge_check"))
    for kind, docs in (("observation", observations), ("survey", surveys),
                       ("weather", weather)) + module_docs:
        for rid, rec in docs.items():
            label_bits = [rec.get("id") or rid]
            if kind == "observation":
                label_bits.append(rec.get("common_name") or rec.get("species") or "")
                if rec.get("survey_id"):
                    label_bits.append(f"· {rec['survey_id']}")
            elif kind == "survey":
                label_bits.append(rec.get("survey_date") or "")
            add(_node(rid, kind, " ".join(b for b in label_bits if b).strip(),
                      summary=geo_privacy.redact(rec) if not precise_locations
            else rec,
            source_file=rec.get("source_file"),
                      source_row=rec.get("source_row"),
                      file_sha256=rec.get("file_sha256"),
                      hash_verified=hash_ok(rec)))
            fid = record_file(rec)
            if fid:
                link(rid, fid, "stored_in")
            if kind == "observation" and rec.get("survey_id"):
                link(rid, rec["survey_id"], "belongs_to",
                     missing=rec["survey_id"] not in surveys)

    # ---- GeoJSON evidence + features -----------------------------------
    geo_node_of_layer = {}
    for layer in GEO_LAYERS:
        ev = geo_evidence.get(f"GEO-{layer}") or {}
        data = geo.get(layer) or {}
        feats = data.get("features") if isinstance(data, dict) else []
        add(_node(f"GEO-{layer}", "geo", ev.get("file") or f"{layer}.geojson",
                  layer=layer, feature_count=len(feats) if isinstance(feats, list) else 0,
                  source_file=ev.get("file"), file_sha256=ev.get("file_sha256")))
        geo_node_of_layer[layer] = f"GEO-{layer}"
        fid = f"file:{ev.get('file')}" if ev.get("file") in files else None
        if fid:
            link(f"GEO-{layer}", fid, "stored_in")
        for i, feat in enumerate(feats or []):
            if not isinstance(feat, dict):
                continue
            props = feat.get("properties") or {}
            name = (props.get("habitat") or props.get("name")
                    or props.get("id") or props.get("type") or "")
            add(_node(f"GEO-{layer}:{i}", "geo_feature",
                      f"{layer}[{i}]" + (f" · {name}" if name else ""),
                      layer=layer, index=i,
                      properties=geo_privacy.redact(props)
                      if not precise_locations else props))
            link(f"GEO-{layer}:{i}", f"GEO-{layer}", "part_of")
    # non-canonical geo layers (e.g. report_boundary) still get evidence nodes
    for eid, ev in geo_evidence.items():
        layer = str(eid)[4:]
        if layer in geo_node_of_layer:
            continue
        add(_node(eid, "geo", ev.get("file") or f"{layer}.geojson",
                  layer=layer, source_file=ev.get("file"),
                  file_sha256=ev.get("file_sha256")))
        geo_node_of_layer[layer] = eid
        fid = f"file:{ev.get('file')}" if ev.get("file") in files else None
        if fid:
            link(eid, fid, "stored_in")

    # ---- claims + verdicts ----------------------------------------------
    claim_ids = set(claims)
    for cid, c in claims.items():
        v = verdicts.get(cid) or {}
        quote = (c.get("quote") or "")[:160]
        add(_node(cid, "claim", quote or cid,
                  quote=c.get("quote"), page=c.get("page"),
                  source_locator=c.get("source_locator"),
                  type=c.get("type"), species_group=c.get("species_group"),
                  verdict=v.get("verdict"), reasoning=v.get("reasoning"),
                  missing=v.get("missing") or [],
                  safer_wording=v.get("safer_wording"),
                  disputed=bool(v.get("disputed")),
                  human_review_required=bool(v.get("human_review_required"))))
        for eid in ([c.get("evidence_id")] if c.get("evidence_id") else []):
            link(cid, eid, "extracted_from")
        for eid in v.get("evidence_for") or []:
            link(cid, eid, "verdict_cites_for")
        for eid in v.get("evidence_against") or []:
            link(cid, eid, "verdict_cites_against")
        # These are textual mentions in model reasoning, not structured
        # evidence citations. Keep the relationship labelled separately.
        reasoning = str(v.get("reasoning") or "")
        for evidence_id in set(
                _REASONING_EVIDENCE_REF.findall(reasoning)):
            link(cid, evidence_id, "reasoning_mentions",
                 source="model_reasoning", structured_citation=False)
        # findings raised against this claim
        for f in findings.values():
            if f.get("node") == "claim" and cid in (f.get("message") or ""):
                link(f["id"], cid, "about")

    # ---- findings --------------------------------------------------------
    def resolve_subject(subject) -> str | None:
        s = str(subject or "")
        m = _LAYER_REF.match(s)
        if m:
            layer, idx = m.group(1), m.group(2)
            base = layer if layer != "report_boundary" else "report_boundary"
            if idx is not None:
                fid = f"GEO-{base}:{idx}"
                return fid if fid in nodes else None
            return geo_node_of_layer.get(base) or geo_node_of_layer.get(layer)
        if s in nodes:
            return s
        if s in claim_ids or s in observations or s in surveys \
                or s in weather or s in pages:
            return s
        cm = _CLAIM_REF.search(s)
        if cm and cm.group(0) in claim_ids:
            return cm.group(0)
        return None

    for fid_, f in findings.items():
        fid_ = f.get("id") or fid_
        add(_node(fid_, "finding", f.get("message") or fid_,
                  rule=f.get("rule"), node=f.get("node"),
                  severity=f.get("severity"), status=f.get("status"),
                  subject=f.get("subject"), message=f.get("message"),
                  evidence=f.get("evidence") or []))
        for eid in f.get("evidence") or []:
            link(fid_, eid, "cites")
        tgt = resolve_subject(f.get("subject"))
        if tgt:
            link(fid_, tgt, "about")

    # ---- challenges, reviews, actions ------------------------------------
    for rid_, r in reviews.items():
        nid = f"review:{rid_}"
        add(_node(nid, "review", f"review r{r.get('round')} → {r.get('claim_id')}",
                  claim_id=r.get("claim_id"), round=r.get("round"),
                  result=r.get("result"), evidence_ids=r.get("evidence_ids") or []))
        if r.get("claim_id") in claim_ids:
            link(nid, r["claim_id"], "reviews")
        for eid in r.get("evidence_ids") or []:
            link(nid, eid, "cites")
    for rid_, ch in challenges.items():
        nid = f"challenge:{rid_}"
        add(_node(nid, "challenge",
                  ch.get("question") or nid,
                  claim_id=ch.get("claim_id"), round=ch.get("round"),
                  challenge_reason=ch.get("challenge_reason")))
        if ch.get("claim_id") in claim_ids:
            link(nid, ch["claim_id"], "questions")
    for aid, a in actions.items():
        # action records are keyed by finding id — prefix to avoid collision
        nid = f"action:{aid}"
        add(_node(nid, "action", a.get("description") or nid,
                  finding_id=a.get("finding_id"), type=a.get("type"),
                  priority=a.get("priority"), status=a.get("status"),
                  closing_test=a.get("closing_test")))
        if a.get("finding_id") in findings:
            link(nid, a["finding_id"], "remediates")

    # Evidence belonging to a LATER/PREVIOUS run of the same project is not
    # part of this run's snapshot. Represent it as an explicit external
    # reference — verified against the source run — instead of a dangling
    # citation.
    def external_ref(sub: str, evid: str, submitted_at: str = "") -> str:
        xid = f"external:{sub}:{evid}"
        if xid in nodes:
            return xid
        doc = store.lookup(sub, evid)
        add(_node(xid, "external_evidence_reference",
                  f"{evid} · run {sub}",
                  source_run=sub, evidence_id=evid,
                  source_file=(doc or {}).get("source_file")
                               or (doc or {}).get("file") or "",
                  file_sha256=(doc or {}).get("file_sha256") or "",
                  verified=doc is not None,
                  submitted_at=submitted_at))
        return xid

    # ---- human finding reviews + evidence requests -------------------------
    for eid, e in human_reviews.items():
        nid = f"hre:{eid}"
        add(_node(nid, "human_review_event",
                  f"{e.get('decision', '?')} by {e.get('reviewer') or '?'}",
                  event_id=eid, finding_id=e.get("finding_id"),
                  run_id=e.get("run_id"), reviewer=e.get("reviewer"),
                  declared_role=e.get("declared_role"),
                  decision=e.get("decision"), rationale=e.get("rationale"),
                  evidence_ids=e.get("evidence_ids") or [],
                  timestamp=e.get("timestamp"),
                  evidence_manifest_sha256=e.get("evidence_manifest_sha256")))
        if e.get("finding_id"):
            link(nid, e["finding_id"], "reviews_finding")
        sources = e.get("evidence_sources") or {}
        for evid in e.get("evidence_ids") or []:
            src = sources.get(evid)
            link(nid, external_ref(src, evid, e.get("timestamp") or "")
                 if src and src != run else evid, "cites")
    for rid_, r in evidence_requests.items():
        nid = f"evreq:{rid_}"
        sub = r.get("submission_run_id") or ""
        add(_node(nid, "evidence_request",
                  f"{r.get('request_type', 'other')}: "
                  f"{(r.get('description') or '')[:120]}",
                  request_id=rid_, finding_id=r.get("finding_id"),
                  request_type=r.get("request_type"),
                  description=r.get("description"),
                  requested_from=r.get("requested_from"),
                  due_date=r.get("due_date"), reviewer=r.get("reviewer"),
                  status=r.get("status"), created_at=r.get("created_at"),
                  submission_run_id=r.get("submission_run_id"),
                  evidence_ids=r.get("evidence_ids") or [],
                  fulfilled_by=r.get("fulfilled_by"),
                  fulfilled_at=r.get("fulfilled_at")))
        if r.get("finding_id"):
            link(nid, r["finding_id"], "about")
        for evid in r.get("evidence_ids") or []:
            link(nid, external_ref(sub, evid, r.get("fulfilled_at") or "")
                 if sub else evid, "fulfilled_with")
    for eid, ev in request_events.items():
        nid = f"evreqev:{eid}"
        add(_node(nid, "evidence_request_event",
                  f"{ev.get('event', 'event')} on {ev.get('request_id', '?')}",
                  event_id=eid, request_id=ev.get("request_id"),
                  event=ev.get("event"), run_id=ev.get("run_id"),
                  reviewer=ev.get("reviewer"), note=ev.get("note"),
                  submission_run_id=ev.get("submission_run_id"),
                  evidence_ids=ev.get("evidence_ids") or [],
                  timestamp=ev.get("timestamp")))
        if ev.get("request_id"):
            link(nid, f"evreq:{ev['request_id']}", "updates")
        ev_sub = ev.get("submission_run_id") or ""
        for evid in ev.get("evidence_ids") or []:
            link(nid, external_ref(ev_sub, evid, ev.get("timestamp") or "")
                 if ev_sub else evid, "cites")

    # ---- dangling references ----------------------------------------------
    # Drop links whose source never became a node (defensive; all callers
    # pass real record/node ids).
    links = [l for l in links if l["from"] in nodes]
    dangling = []
    node_ids = set(nodes)
    for l in links:
        if l["to"] not in node_ids:
            dangling.append({"from": l["from"], "ref": l["to"], "rel": l["rel"]})
    for rid, rec in observations.items():
        sid = rec.get("survey_id")
        if sid and sid not in surveys:
            dangling.append({"from": rid, "ref": sid, "rel": "belongs_to",
                             "reason": "survey not present in submitted records"})
    # links to missing survey ids were still emitted with missing=True; keep
    # one canonical dangling entry per (from, ref)
    seen, dedup = set(), []
    for d in dangling:
        key = (d["from"], d["ref"], d["rel"])
        if key not in seen:
            seen.add(key)
            dedup.append(d)

    kind_order = ["file", "page", "observation", "survey", "weather", "pond",
                  "sample", "lab_result", "refuge", "refuge_check", "geo",
                  "geo_feature", "claim", "finding", "challenge", "review",
                  "action", "human_review_event", "evidence_request",
                  "evidence_request_event", "external_evidence_reference"]
    ordered = sorted(nodes.values(),
                     key=lambda n: (kind_order.index(n["kind"])
                                    if n["kind"] in kind_order else 99,
                                    n["id"]))
    return {
        "run_id": run,
        "project": meta.get("folder") or meta.get("name") or "",
        "manifest_sha256": manifest.get("manifest_sha256")
                           or meta.get("evidence_manifest_sha256") or "",
        "nodes": ordered,
        "links": links,
        "dangling": dedup,
        "stats": {
            "files": len(files),
            "claims": len(claims),
            "verdicts": len(verdicts),
            "findings": len(findings),
            "observations": len(observations),
            "surveys": len(surveys),
            "pages": len(pages),
            "geo_layers": len(geo_node_of_layer),
            "links": len(links),
            "dangling": len(dedup),
            "human_review_events": len(human_reviews),
            "evidence_requests": len(evidence_requests),
            "evidence_request_events": len(request_events),
        },
    }
