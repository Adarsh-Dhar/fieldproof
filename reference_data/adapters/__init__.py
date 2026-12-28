"""Source-specific normalisers for the FieldProof reference-data pipeline.

Each adapter module exposes ``map_row(src, raw, source_file, source_row,
geometry, data_dir)`` which returns a normalised record dict (or a list of
dicts, or None to skip the row). Adapters must preserve every original
source field inside ``raw_properties_json`` and must never convert a
source summary/metric into an individual observation count.
"""
