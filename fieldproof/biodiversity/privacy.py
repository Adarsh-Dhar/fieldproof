"""Location sanitisation for external biodiversity reference records.

Reference records carry publisher coordinates that can be just as
sensitive as project evidence (roosts, breeding sites, rare species).
Every API surface that returns reference records must apply the same
precise-location policy as the evidence workflows: callers without
``evidence.precise_locations`` receive records with precise fields
removed and raw publisher properties withheld entirely.
"""
from __future__ import annotations

# Top-level record fields that reveal a precise location.
PRECISE_FIELDS = {
    "latitude", "longitude", "decimalLatitude", "decimalLongitude",
    "decimallatitude", "decimallongitude",
    "easting", "northing", "utm_easting", "utm_northing",
    "osgb_easting", "osgb_northing", "x_coord", "y_coord",
    "grid_reference", "gridReference", "gridreference",
    "geometry", "geometry_json", "geom", "coordinates", "shape",
    "verbatimCoordinates", "verbatimLatitude", "verbatimLongitude",
    "verbatimcoordinates", "verbatimlatitude", "verbatimlongitude",
    "wkt", "wellknowntext",
}

# Nested keys (inside raw_properties or query_context) treated the same.
_NESTED_PRECISE = PRECISE_FIELDS | {
    "lat", "lon", "lng", "long", "utmZone", "utm_zone",
}

_MAX_DEPTH = 24


def _normalise(key) -> str:
    return str(key).lower().replace("_", "").replace("-", "")


_PRECISE_NORMALISED = {_normalise(f) for f in _NESTED_PRECISE}


def _is_precise_key(key) -> bool:
    return _normalise(key) in _PRECISE_NORMALISED


def sanitize_value(value, _depth: int = 0):
    """Recursively remove precise-location keys from an arbitrary structure.

    Used for stored link query_context and any nested publisher properties
    we choose to expose. Unknown coordinate-bearing raw structures are
    removed rather than partially rounded.
    """
    if _depth > _MAX_DEPTH:
        return None
    if isinstance(value, dict):
        out = {}
        for k, v in value.items():
            if _is_precise_key(k):
                continue
            out[k] = sanitize_value(v, _depth + 1)
        return out
    if isinstance(value, (list, tuple)):
        return [sanitize_value(v, _depth + 1) for v in value]
    return value


def sanitize_record(record: dict, allow_precise: bool) -> dict:
    """Return a copy of a reference record with precise locations removed
    unless the caller holds precise-location permission.

    Non-location attributes (species names, dates, providers, licences,
    verification status) are preserved. ``raw_properties`` is always
    withheld from unauthorised callers — publisher payloads can carry
    unrecognised coordinate fields or embedded geometry.
    """
    if allow_precise:
        return dict(record)
    out = {}
    for k, v in record.items():
        if _is_precise_key(k):
            continue
        if k == "raw_properties":
            continue
        out[k] = v
    out["location_redacted"] = True
    return out
