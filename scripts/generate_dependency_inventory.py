#!/usr/bin/env python3
"""Generate a local dependency inventory from requirements and npm lockfiles.

This reads metadata already present on disk; it makes no network requests and
never invents a license when metadata is absent.
"""
from __future__ import annotations

import argparse
import importlib.metadata
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def canonical_name(value: str) -> str:
    return re.sub(r"[-_.]+", "-", value).lower()


def parse_requirements(path: Path) -> list[dict[str, str]]:
    entries: list[dict[str, str]] = []
    if not path.is_file():
        return entries
    pattern = re.compile(r"^\s*([A-Za-z0-9_.-]+)(?:\[[^]]+\])?\s*(.*)$")
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line or line.startswith(("-", "git+", "http://", "https://")):
            continue
        match = pattern.match(line)
        if not match:
            continue
        entries.append({"name": match.group(1), "specifier": match.group(2).strip()})
    return entries


def python_distribution(name: str) -> dict[str, Any]:
    try:
        dist = importlib.metadata.distribution(name)
    except importlib.metadata.PackageNotFoundError:
        return {"installed": False, "version": None, "license": None,
                "project_urls": []}
    metadata = dist.metadata
    license_value = metadata.get("License-Expression") or metadata.get("License")
    urls = metadata.get_all("Project-URL") or []
    classifiers = metadata.get_all("Classifier") or []
    license_classifiers = [
        item.split("::", 2)[-1].strip()
        for item in classifiers if item.startswith("License ::")
    ]
    return {
        "installed": True,
        "version": dist.version,
        "license": license_value or (license_classifiers[0] if license_classifiers else None),
        "project_urls": urls,
    }


def npm_inventory(root: Path) -> dict[str, Any]:
    lock_path = root / "frontend" / "package-lock.json"
    package_path = root / "frontend" / "package.json"
    if not lock_path.is_file():
        return {"lockfile_version": None, "count": 0, "packages": []}
    lock = json.loads(lock_path.read_text(encoding="utf-8"))
    package_json = json.loads(package_path.read_text(encoding="utf-8")) if package_path.is_file() else {}
    direct_runtime = set((package_json.get("dependencies") or {}).keys())
    direct_dev = set((package_json.get("devDependencies") or {}).keys())
    packages = []
    for location, value in (lock.get("packages") or {}).items():
        if not location.startswith("node_modules/"):
            continue
        name = location.split("node_modules/")[-1]
        packages.append({
            "name": name,
            "version": value.get("version"),
            "license": value.get("license"),
            "direct": name in direct_runtime or name in direct_dev,
            "dependency_type": (
                "runtime" if name in direct_runtime else
                "development" if name in direct_dev else "transitive"
            ),
            "optional": bool(value.get("optional", False)),
            "dev": bool(value.get("dev", False)),
            "resolved": value.get("resolved"),
        })
    packages.sort(key=lambda item: (item["name"], item.get("version") or ""))
    return {
        "lockfile_version": lock.get("lockfileVersion"),
        "count": len(packages),
        "packages_with_license_metadata": sum(bool(p.get("license")) for p in packages),
        "packages_missing_license_metadata": [p["name"] for p in packages if not p.get("license")],
        "packages": packages,
    }


def collect_inventory(root: Path) -> dict[str, Any]:
    requirements = parse_requirements(root / "requirements.txt")
    python = []
    for requirement in requirements:
        metadata = python_distribution(requirement["name"])
        python.append({**requirement, **metadata})
    return {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "repository": root.name,
        "python_direct_requirements": python,
        "python_direct_count": len(python),
        "python_direct_missing_installed_metadata": [
            item["name"] for item in python if not item["installed"]
        ],
        "npm": npm_inventory(root),
        "notes": [
            "License fields are copied from local package metadata and may be missing or incomplete.",
            "Review each package's LICENSE and NOTICE files before redistribution.",
            "System packages and container base images require a separate image-level inventory.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, default=Path("third_party_inventory.json"))
    args = parser.parse_args()
    root = args.root.resolve()
    inventory = collect_inventory(root)
    output = args.output if args.output.is_absolute() else root / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(inventory, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote {output}")
    print(f"Python direct requirements: {inventory['python_direct_count']}")
    print(f"npm lockfile packages: {inventory['npm']['count']}")
    missing_npm = len(inventory['npm'].get('packages_missing_license_metadata', []))
    print(f"npm packages missing license metadata: {missing_npm}")
    missing_python = len(inventory['python_direct_missing_installed_metadata'])
    print(f"Python direct requirements not installed in this environment: {missing_python}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
