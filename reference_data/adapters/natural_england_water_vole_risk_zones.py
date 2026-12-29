"""Natural England Water Vole Risk Zones (East Anglia) adapter.

These polygons are a *modelled habitat-risk layer* (red/amber/green/white
zones), not animal observations. Rows are kept as ``reference_zone``
records so downstream code cannot mistake them for survey evidence.
"""
from __future__ import annotations

from . import common


def map_row(src, raw, source_file, source_row, geometry, data_dir):
    rec = common.make_row(
        src, raw, source_file, source_row,
        record_kind="reference_zone",
        geometry=geometry, data_dir=data_dir,
        occurrence_status="modelled_risk_zone_not_an_observation",
        basis_of_record=common.pick(raw, "basis") or "predictive_habitat_risk_model",
    )
    rec["data_limitations"] = (
        "Natural England modelled water vole risk zone (East Anglia); "
        "not a survey record and not evidence of presence or absence."
    )
    return rec
