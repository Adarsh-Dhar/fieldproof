"""GBIF downloader: request payload, polling and archive save (mocked HTTP)."""
import importlib.util
import io
import json
import sys
import zipfile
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


gbif = _load("download_gbif_dataset")


def _fake_zip_bytes():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("occurrence.txt", "occurrenceID\n1\n")
    return buf.getvalue()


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


def test_requires_credentials(monkeypatch):
    monkeypatch.delenv("GBIF_USERNAME", raising=False)
    monkeypatch.delenv("GBIF_PASSWORD", raising=False)
    with pytest.raises(SystemExit):
        gbif._auth_header()


def test_request_poll_download_flow(monkeypatch, tmp_path):
    monkeypatch.setenv("GBIF_USERNAME", "fieldproof")
    monkeypatch.setenv("GBIF_PASSWORD", "secret")
    monkeypatch.setenv("GBIF_NOTIFICATION_EMAIL", "ops@example.org")
    monkeypatch.setenv("FIELDPROOF_REFERENCE_DATA_DIR", str(tmp_path))

    calls = []

    def fake_request_json(method, url, payload=None, headers=None):
        calls.append((method, url, payload))
        if method == "POST":
            return 202, {"key": "DL-123"}
        # status poll -> SUCCEEDED with a link
        return 200, {"status": "SUCCEEDED",
                     "downloadLink": "https://api.gbif.org/v1/occurrence/download/DL-123/download"}

    monkeypatch.setattr(gbif, "_request_json", fake_request_json)
    monkeypatch.setattr(gbif.time, "sleep", lambda s: None)
    monkeypatch.setattr(gbif, "_open",
                        lambda req, timeout=120: _Resp(_fake_zip_bytes()))

    monkeypatch.setattr(sys, "argv", [
        "download_gbif_dataset.py",
        "--dataset-key", "1e266c3d-92ef-4d5a-8e4a-c04742c772c3",
        "--source-id", "ukbms_butterfly_occurrence_records",
        "--poll-interval", "0",
    ])
    assert gbif.main() == 0

    post = calls[0]
    assert post[0] == "POST"
    assert post[2]["predicate"]["value"] == "1e266c3d-92ef-4d5a-8e4a-c04742c772c3"
    assert post[2]["format"] == "DWCA"
    assert post[2]["creator"] == "fieldproof"

    outdir = tmp_path / "raw" / "ukbms_butterfly_occurrence_records"
    zips = list(outdir.glob("gbif_*.zip"))
    assert len(zips) == 1
    with zipfile.ZipFile(zips[0]) as z:
        assert "occurrence.txt" in z.namelist()
    meta = json.loads((outdir / "gbif_download_metadata.json").read_text())
    assert meta["gbif_download_key"] == "DL-123"
