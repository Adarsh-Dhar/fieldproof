"""Geodesic helpers for radius queries over WGS84 reference records.

Pure stdlib math — no new dependencies. The repository prefilters with a
bounding box in SQL and confirms candidates with haversine distance here.
"""
from __future__ import annotations

import math

EARTH_RADIUS_KM = 6371.0088


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two WGS84 points."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(min(1.0, math.sqrt(a)))


def bounding_box(lat: float, lon: float, radius_km: float) -> tuple[float, float, float, float]:
    """(min_lat, max_lat, min_lon, max_lon) enclosing a radius, clamped to
    valid WGS84 ranges. Longitude wrap is not handled — reference data is
    Britain-focused; callers near the antimeridian should widen manually."""
    if radius_km <= 0:
        return lat, lat, lon, lon
    lat_delta = math.degrees(radius_km / EARTH_RADIUS_KM)
    # At high latitudes a degree of longitude shrinks; guard the pole case.
    cos_lat = max(abs(math.cos(math.radians(lat))), 1e-6)
    lon_delta = min(180.0, math.degrees(radius_km / (EARTH_RADIUS_KM * cos_lat)))
    return (max(-90.0, lat - lat_delta), min(90.0, lat + lat_delta),
            max(-180.0, lon - lon_delta), min(180.0, lon + lon_delta))
