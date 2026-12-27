#!/usr/bin/env python3
"""Generate a sparse file just above FieldProof's configured upload limit."""
from __future__ import annotations
import argparse
from pathlib import Path

p = argparse.ArgumentParser()
p.add_argument("--output", type=Path, default=Path("/tmp/fieldproof-oversize-test.bin"))
p.add_argument("--max-mb", type=int, default=50)
a = p.parse_args()
a.output.parent.mkdir(parents=True, exist_ok=True)
size = a.max_mb * 1024 * 1024 + 1
a.output.parent.mkdir(parents=True, exist_ok=True)
with a.output.open("wb") as f:
    f.truncate(size)
print(f"Created sparse test file: {a.output} ({size} bytes)")
print("This is a local negative-test fixture. Do not upload to a production system.")
