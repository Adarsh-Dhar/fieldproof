"""GBIF synchronous occurrence downloader: pagination, mapping, provenance."""
import csv
import importlib.util
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "reference_data"))


def _load(name):
    spec = importlib.util.spec_from_file_location(
        name, ROOT / "reference_data" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


gbif = _load("download_gbif_occurrences")


class _Resp:
    def __init__(self, payload):
        self._b = payload if isinstance(payload, bytes) else json.dumps(payload).encode()

    def read(self, n=-1):
        if n == -1 or n >= len(self._b):
            out, self._b = self._b, b""
            return out
        out, self._b = self._b[:n], self._b[n:]
        return out

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _occ(key, **kw):
    base = {
        "key": key, "gbifID": key, "occurrenceID": f"occ-{key}",
        "datasetKey": "ds-key", "datasetName": "Test Dataset",
        "scientificName": "Muscardinus avellanarius (Linnaeus, 1758)",
        "species": "Muscardinus avellanarius",
        "vernacularName": "Hazel Dormouse",
        "class": "Mammalia", "basisOfRecord": "HUMAN_OBSERVATION",
        "occurrenceStatus": "PRESENT", "eventDate": "2020-05-01",
        "decimalLatitude": 50.1, "decimalLongitude": -2.2,
        "coordinateUncertaintyInMeters": 100.0,
        "license": "http://creativecommons.org/licenses/by-nc/4.0/legalcode",
        "rightsHolder": "Test Publisher",
        "dynamicProperties": {"RecordType": "Nest in veg.",
                              "RecordTypeReliability": "Good"},
    }
    base.update(kw)
    return base


def test_pagination_until_end_of_records(monkeypatch):
    pages = [
        {"count": 5, "endOfRecords": False,
         "results": [_occ(i) for i in range(1, 4)]},
        {"count": 5, "endOfRecords": False,
         "results": [_occ(i) for i in range(4, 6)]},
    ]
    calls = []

    def fake_get(url, timeout):
        if "/dataset/" in url:
            return {"title": "Test Dataset",
                    "license": "http://creativecommons.org/licenses/by-nc/4.0/",
                    "doi": "10.15468/test", "citation": {"text": "cite me"}}
        calls.append(url)
        return pages[len(calls) - 1] if len(calls) <= len(pages) else \
            {"count": 5, "endOfRecords": True, "results": []}

    # two dataset/search calls: first returns page1, second page2
    seq = iter(pages)

    def fake_get2(url, timeout):
        if "/dataset/" in url:
            return {"title": "Test Dataset",
                    "license": "http://creativecommons.org/licenses/by-nc/4.0/",
                    "doi": "10.15468/test", "citation": {"text": "cite me"}}
        return next(seq)

    monkeypatch.setattr(gbif, "_get_json", fake_get2)
    monkeypatch.setattr(gbif.time, "sleep", lambda *_: None)
    collected = [r for _o, res, _c, _e in
                 gbif.iter_occurrence_pages("ds-key", None, 30, 0)
                 for r in res]
    assert len(collected) == 5
    assert [c["key"] for c in collected] == [1, 2, 3, 4, 5]


def test_max_records_stops_early(monkeypatch):
    payload = {"count": 100, "endOfRecords": False,
               "results": [_occ(i) for i in range(1, 4)]}
    monkeypatch.setattr(gbif, "_get_json",
                        lambda url, timeout: (
                            {"title": "t"} if "/dataset/" in url else payload))
    monkeypatch.setattr(gbif.time, "sleep", lambda *_: None)
    collected = [r for _o, res, _c, _e in
                 gbif.iter_occurrence_pages("ds-key", 2, 30, 0)
                 for r in res]
    # first page yields 3 rows then loop stops because offset(3) >= max(2)
    assert len(collected) == 3


def test_occurrence_to_row_mapping_and_raw_preservation():
    meta = {"title": "Test Dataset",
            "license": "http://creativecommons.org/licenses/by-nc/4.0/",
            "doi": "10.15468/test",
            "citation": {"text": "cite me"}}
    row = gbif.occurrence_to_row(_occ(42), "gbif_ptes_ndd_public", meta,
                                 "ds-key", "2026-12-29")
    assert row["record_id"] == "GBIF:42"
    assert row["source_record_id"] == "occ-42"
    assert row["scientific_name"] == "Muscardinus avellanarius"
    assert row["common_name"] == "Hazel Dormouse"
    assert row["record_kind"] == "occurrence"
    assert row["verification_status"] == "not_supplied"
    assert row["not_project_survey_evidence"] is True
    assert "by-nc" in row["licence"]
    # reliability stays in raw properties, not overstated as verification
    raw = json.loads(row["raw_properties_json"])
    assert raw["dynamicProperties"]["RecordTypeReliability"] == "Good"
    assert raw["dynamicProperties"]["RecordType"] == "Nest in veg."


def test_occurrence_to_row_missing_fields():
    row = gbif.occurrence_to_row({"key": 7}, "src", None, "ds", "2026-01-01")
    assert row["record_id"] == "GBIF:7"
    assert row["scientific_name"] == ""
    assert row["latitude"] == ""
    assert row["licence"] == ""


def test_main_writes_csv_and_jsonl(monkeypatch, tmp_path):
    payload = {"count": 2, "endOfRecords": True,
               "results": [_occ(1), _occ(2)]}
    monkeypatch.setattr(gbif, "_get_json",
                        lambda url, timeout: (
                            {"title": "Test Dataset", "license": "CC BY-NC 4.0",
                             "doi": "10.15468/test", "citation": {}}
                            if "/dataset/" in url else payload))
    monkeypatch.setattr(gbif.time, "sleep", lambda *_: None)
    monkeypatch.setattr(sys, "argv", [
        "download_gbif_occurrences.py",
        "--dataset-key", "ds-key",
        "--source-id", "gbif_test_public",
        "--data-dir", str(tmp_path)])
    assert gbif.main() == 0

    csv_path = tmp_path / "normalized" / "gbif_test_public_occurrences.csv"
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8")))
    assert len(rows) == 2
    assert {r["source_id"] for r in rows} == {"gbif_test_public"}
    assert all(r["record_kind"] == "occurrence" for r in rows)

    jsonl = (tmp_path / "raw" / "gbif_test_public" / "occurrences.jsonl") \
        .read_text(encoding="utf-8").strip().splitlines()
    assert len(jsonl) == 2
    assert json.loads(jsonl[0])["key"] == 1

    meta = json.loads(
        (tmp_path / "raw" / "gbif_test_public" /
         "gbif_dataset_metadata.json").read_text(encoding="utf-8"))
    assert meta["dataset_key"] == "ds-key"
    assert meta["doi"] == "10.15468/test"


def test_retry_on_http_error(monkeypatch):
    calls = {"n": 0}

    class _F:
        def read(self):
            return b'{"ok": true}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def flaky_open(req, timeout):
        calls["n"] += 1
        if calls["n"] < 2:
            raise gbif.HTTPError(req.full_url, 429, "rate", {}, None)
        return _F()

    monkeypatch.setattr(gbif, "_open", flaky_open)
    monkeypatch.setattr(gbif.time, "sleep", lambda *_: None)
    assert gbif._get_json("https://api.gbif.org/v1/test", 5) == {"ok": True}
    assert calls["n"] == 2
