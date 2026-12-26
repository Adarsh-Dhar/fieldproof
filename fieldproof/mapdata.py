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


def _is_num(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) \
        and math.isfinite(x)


def _position_ok(p) -> bool:
    """A GeoJSON position: [lon, lat(, alt)] with finite values in range."""
    return isinstance(p, (list, tuple)) and len(p) >= 2 \
        and _is_num(p[0]) and _is_num(p[1]) \
        and -180 <= p[0] <= 180 and -90 <= p[1] <= 90


def _line_ok(coords) -> bool:
    return isinstance(coords, list) and len(coords) >= 2 \
        and all(_position_ok(p) for p in coords)


def _ring_ok(ring) -> bool:
    return isinstance(ring, list) and len(ring) >= 4 \
        and _position_ok(ring[0]) \
        and all(_position_ok(p) for p in ring) \
        and all(math.isclose(float(ring[0][k]), float(ring[-1][k]),
                             abs_tol=1e-7) for k in (0, 1))


def _poly_ok(coords) -> bool:
    return isinstance(coords, list) and len(coords) >= 1 \
        and all(_ring_ok(r) for r in coords)


def _geom_error(geom) -> str | None:
    """Return None when `geom` is a WGS84 GeoJSON geometry Leaflet can draw,
    else a short reason it was rejected."""
    if not isinstance(geom, dict):
        return "geometry is not an object"
    t, c = geom.get("type"), geom.get("coordinates")
    if t == "Point":
        ok = _position_ok(c)
    elif t == "MultiPoint":
        ok = isinstance(c, list) and len(c) >= 1 and all(_position_ok(p) for p in c)
    elif t == "LineString":
        ok = _line_ok(c)
    elif t == "MultiLineString":
        ok = isinstance(c, list) and len(c) >= 1 and all(_line_ok(l) for l in c)
    elif t == "Polygon":
        ok = _poly_ok(c)
    elif t == "MultiPolygon":
        ok = isinstance(c, list) and len(c) >= 1 and all(_poly_ok(p) for p in c)
    else:
        return f"unsupported geometry type {t!r}"
    return None if ok else f"{t} has missing, empty or out-of-range coordinates"


def _geo_layer(run: str, name: str, warnings: list) -> dict:
    """Copy a stored GeoJSON layer into a FeatureCollection with provenance.

    Malformed or missing optional layers degrade to an empty collection plus
    a warning — the map endpoint must never fail because one file is bad.
    `feature_index` always refers to the source FeatureCollection position,
    even when earlier features were skipped.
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
        geom = feat.get("geometry") if isinstance(feat, dict) else None
        err = _geom_error(geom)
        if err is not None:
            warnings.append(f"{name}: feature {i} skipped ({err})")
            continue
        props = dict(feat.get("properties") or {})
        if not isinstance(props, dict):
            props = {}
        props["_fieldproof"] = {**prov, "feature_index": i}
        fc["features"].append({"type": "Feature",
                               "geometry": geom,
                               "properties": props})
    return fc


def _number(value):
    try:
        x = float(str(value).strip())
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, AttributeError):
        return None


def _observation_feature(run: str, obs: dict, findings_for: dict,
                         precise: bool = True) -> dict | None:
    lat, lon = _number(obs.get("lat")), _number(obs.get("lon"))
    if lat is None or lon is None or not (-90 <= lat <= 90) \
            or not (-180 <= lon <= 180):
        return None
    if not precise:
        # Callers without evidence.precise_locations get ~1 km coarsened
        # coordinates — enough to show the survey area, never a roost.
        lat, lon = round(lat, 2), round(lon, 2)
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
        "precise_redacted": not precise,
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


def _unlocated(obs: dict, reason: str, precise: bool = True) -> dict:
    entry = {"id": obs.get("id"), "reason": reason,
             "source_file": obs.get("source_file"),
             "source_row": obs.get("source_row"),
             "file_sha256": obs.get("file_sha256")}
    if precise:
        entry["lat"] = obs.get("lat")
        entry["lon"] = obs.get("lon")
    return entry


def _habitat_index(subject: str):
    """Parse 'habitats[2]' -> 2; None for anything else."""
    s = str(subject or "")
    if s.startswith("habitats[") and s.endswith("]"):
        try:
            return int(s[len("habitats["):-1])
        except ValueError:
            return None
    return None


def map_payload(run: str, precise_locations: bool = True) -> dict:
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
        feat = _observation_feature(run, obs, findings_for,
                                    precise=precise_locations)
        if feat is None:
            lat, lon = _number(obs.get("lat")), _number(obs.get("lon"))
            if lat is None or lon is None:
                reason = "missing or non-numeric latitude/longitude"
            else:
                reason = "coordinates outside valid range"
            unlocated.append(_unlocated(obs, reason,
                                        precise=precise_locations))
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
            if crs == WGS84 and _geom_error(geom) is not None:
                warnings.append(
                    f"{f.get('id')}: route gap geometry failed validation "
                    f"({_geom_error(geom)}); overlay not rendered")
            elif crs == WGS84:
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
            # Match by source feature_index, not list position — earlier
            # malformed features may have been skipped during validation.
            emitted = next(
                (ft for ft in habitats_fc["features"]
                 if (ft["properties"].get("_fieldproof") or {})
                 .get("feature_index") == idx),
                None)
            if emitted is not None:
                props = dict(emitted["properties"])
                props.update({"kind": "habitat_coverage_review",
                              "finding_id": f.get("id"), "rule": rule,
                              "severity": f.get("severity"),
                              "status": f.get("status"),
                              "message": f.get("message"),
                              "subject": f.get("subject"),
                              "evidence": f.get("evidence") or [],
                              "_fieldproof": {**(props.get("_fieldproof") or {}),
                                              "layer": "coverage_gaps"}})
                gaps["features"].append({"type": "Feature",
                                         "geometry": emitted["geometry"],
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
        "precise_locations": bool(precise_locations),
        "related_findings": related_findings,
        "warnings": warnings,
    }
