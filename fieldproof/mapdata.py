"""Build the run-scoped geographic evidence payload for the Evidence Map.

Everything is read from the audit run's ingested snapshot (meta.geo,
observation/finding records, evidence records) — never from the live project
folder — so an old audit always shows the evidence it actually assessed.
"""
import math

from . import store

GEO_LAYERS = ("boundary", "habitats", "planned_route", "survey_tracks")
GEO_EVIDENCE = {name: f"GEO-{name}" for name in GEO_LAYERS}
WGS84 = "EPSG:4326"


def _fc() -> dict:
    return {"type": "FeatureCollection", "features": []}


def _provenance(run: str, layer: str) -> dict:
    ev = store.get(run, "evidence", GEO_EVIDENCE[layer]) or {}
    return {"layer": layer,
            "source_evidence_id": GEO_EVIDENCE[layer],
            "source_file": ev.get("file") or ev.get("source_name") or "",
            "file_sha256": ev.get("file_sha256") or ""}


def _geo_layer(run: str, name: str, warnings: list) -> dict:
    """Copy a stored GeoJSON layer into a FeatureCollection with provenance.

    Malformed or missing optional layers degrade to an empty collection plus
    a warning — the map endpoint must never fail because one file is bad.
    """
    fc = _fc()
    prov = _provenance(run, name)
    data = (store.get(run, "meta", "geo") or {}).get(name)
    if data is None:
        warnings.append(f"{name}: no GeoJSON layer in this run's snapshot")
        return fc
    if not isinstance(data, dict) or data.get("type") != "FeatureCollection" \
            or not isinstance(data.get("features"), list):
        warnings.append(f"{name}: stored GeoJSON is not a FeatureCollection")
        return fc
    for i, feat in enumerate(data["features"]):
        if not isinstance(feat, dict) or not isinstance(feat.get("geometry"), dict):
            warnings.append(f"{name}: feature {i} has no usable geometry; skipped")
            continue
        props = dict(feat.get("properties") or {})
        props["_fieldproof"] = {**prov, "feature_index": i}
        fc["features"].append({"type": "Feature",
                               "geometry": feat["geometry"],
                               "properties": props})
    return fc


def _number(value):
    try:
        x = float(str(value).strip())
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, AttributeError):
        return None


def _observation_feature(run: str, obs: dict, findings_for: dict) -> dict | None:
    lat, lon = _number(obs.get("lat")), _number(obs.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90) \
            or not (-180 <= lon <= 180):
        return None
    ci = obs.get("coordinate_ingestion") or {}
    props = {
        "id": obs.get("id"),
        "source_id": obs.get("source_id") or obs.get("id"),
        "survey_id": obs.get("survey_id"),
        "species": obs.get("species"),
        "taxon": obs.get("taxon") or obs.get("species"),
        "common_name": obs.get("common_name"),
        "activity": obs.get("activity"),
        "datetime": obs.get("datetime"),
        "date": obs.get("date"),
        "time": obs.get("time"),
        "location_name": obs.get("location_name"),
        "lat": lat, "lon": lon,
        "uncertainty_m": _number(obs.get("uncertainty_m")
                                 if obs.get("uncertainty_m") is not None
                                 else ci.get("uncertainty_m")),
        "source_file": obs.get("source_file"),
        "source_row": obs.get("source_row"),
        "file_sha256": obs.get("file_sha256"),
        "related_findings": findings_for.get(obs.get("id"), []),
        "_fieldproof": {"layer": "observations",
                        "source_file": obs.get("source_file") or "",
                        "file_sha256": obs.get("file_sha256") or "",
                        "source_row": obs.get("source_row")},
    }
    # GeoJSON coordinate order is [longitude, latitude].
    return {"type": "Feature",
            "geometry": {"type": "Point", "coordinates": [lon, lat]},
            "properties": props}


def _unlocated(obs: dict, reason: str) -> dict:
    return {"id": obs.get("id"), "reason": reason,
            "source_file": obs.get("source_file"),
            "source_row": obs.get("source_row"),
            "lat": obs.get("lat"), "lon": obs.get("lon"),
            "file_sha256": obs.get("file_sha256")}


def _habitat_index(subject: str):
    """Parse 'habitats[2]' -> 2; None for anything else."""
    s = str(subject or "")
    if s.startswith("habitats[") and s.endswith("]"):
        try:
            return int(s[len("habitats["):-1])
        except ValueError:
            return None
    return None


def map_payload(run: str) -> dict:
    warnings: list[str] = []
    geo = store.get(run, "meta", "geo") or {}
    meta = store.get(run, "meta", "project") or {}
    manifest = store.get(run, "meta", "evidence_manifest") or {}
    findings = list(store.all_(run, "finding").values())

    layers = {name: _geo_layer(run, name, warnings) for name in GEO_LAYERS}

    # ---- observations -------------------------------------------------
    obs_fc = _fc()
    unlocated = []
    obs_records = store.all_(run, "observation")
    # finding ids per observation id (subject or evidence reference)
    findings_for: dict[str, list[str]] = {}
    for f in findings:
        subs = {f.get("subject")} | set(f.get("evidence") or [])
        for oid in subs:
            if oid in obs_records:
                findings_for.setdefault(oid, []).append(f.get("id"))
    for oid, obs in obs_records.items():
        feat = _observation_feature(run, obs, findings_for)
        if feat is None:
            lat, lon = _number(obs.get("lat")), _number(obs.get("lon"))
            if lat is None or lon is None:
                reason = "missing or non-numeric latitude/longitude"
            else:
                reason = "coordinates outside valid range"
            unlocated.append(_unlocated(obs, reason))
        else:
            obs_fc["features"].append(feat)
    layers["observations"] = obs_fc

    # ---- coverage discrepancies ---------------------------------------
    gaps = _fc()
    related_ids: set[str] = set()
    habitats_fc = layers["habitats"]
    for f in findings:
        geom = f.get("unmatched_geometry")
        crs = f.get("unmatched_geometry_crs")
        if isinstance(geom, dict) and geom.get("type"):
            if crs == WGS84:
                props = {"kind": "route_discrepancy",
                         "finding_id": f.get("id"), "rule": f.get("rule"),
                         "severity": f.get("severity"),
                         "status": f.get("status"),
                         "message": f.get("message"),
                         "subject": f.get("subject"),
                         "evidence": f.get("evidence") or [],
                         "_fieldproof": {"layer": "coverage_gaps",
                                         "source_file": "",
                                         "file_sha256": ""}}
                gaps["features"].append({"type": "Feature",
                                         "geometry": geom,
                                         "properties": props})
                related_ids.add(f.get("id"))
            else:
                warnings.append(
                    f"{f.get('id')}: route gap geometry has unsupported CRS "
                    f"{crs or 'unspecified'}; overlay not rendered")
        idx = _habitat_index(f.get("subject"))
        rule = f.get("rule") or ""
        if idx is not None and ("HABITAT" in rule or "COVERAGE" in rule):
            src = (geo.get("habitats") or {}).get("features") or []
            prov_feat = (habitats_fc["features"][idx]["properties"]
                         .get("_fieldproof") or {}) \
                if idx < len(habitats_fc["features"]) else {}
            if 0 <= idx < len(src) and isinstance(src[idx], dict) \
                    and isinstance(src[idx].get("geometry"), dict):
                feat = src[idx]
                props = dict(feat.get("properties") or {})
                props.update({"kind": "habitat_coverage_review",
                              "finding_id": f.get("id"), "rule": rule,
                              "severity": f.get("severity"),
                              "status": f.get("status"),
                              "message": f.get("message"),
                              "subject": f.get("subject"),
                              "evidence": f.get("evidence") or [],
                              "_fieldproof": {**prov_feat,
                                              "layer": "coverage_gaps"}})
                gaps["features"].append({"type": "Feature",
                                         "geometry": feat["geometry"],
                                         "properties": props})
                related_ids.add(f.get("id"))
            else:
                warnings.append(
                    f"{f.get('id')}: habitat index {idx} has no matching "
                    "habitat feature; overlay not rendered")
    layers["coverage_gaps"] = gaps

    # Related findings exposed for the inspector: everything the map links to.
    related = [f for f in findings if f.get("id") in related_ids
               or f.get("rule", "").startswith("GEO-")
               or f.get("subject") in obs_records]
    # de-duplicate while preserving order
    seen, related_findings = set(), []
    for f in related:
        if f.get("id") not in seen:
            seen.add(f.get("id"))
            related_findings.append(f)

    return {
        "run_id": run,
        "project": meta.get("folder") or meta.get("name") or "",
        "crs": WGS84,
        "manifest_sha256": manifest.get("manifest_sha256")
                           or meta.get("evidence_manifest_sha256") or "",
        "layers": layers,
        "unlocated_observations": unlocated,
        "related_findings": related_findings,
        "warnings": warnings,
    }
