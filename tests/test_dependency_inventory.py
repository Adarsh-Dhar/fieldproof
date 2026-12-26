import json
from pathlib import Path

from scripts.generate_dependency_inventory import (
    collect_inventory,
    npm_inventory,
    parse_requirements,
)


def test_parse_requirements_ignores_comments_and_options(tmp_path):
    path = tmp_path / "requirements.txt"
    path.write_text(
        "fastapi==0.168.3\n"
        "reportlab>=4.2,<5  # PDF\n"
        "-r other.txt\n"
        "# comment\n",
        encoding="utf-8",
    )
    parsed = parse_requirements(path)
    assert parsed == [
        {"name": "fastapi", "specifier": "==0.168.3"},
        {"name": "reportlab", "specifier": ">=4.2,<5"},
    ]


def test_npm_inventory_includes_transitive_versions_and_license_metadata(tmp_path):
    frontend = tmp_path / "frontend"
    frontend.mkdir()
    (frontend / "package.json").write_text(json.dumps({
        "dependencies": {"react": "^18"},
        "devDependencies": {"vitest": "^2"},
    }))
    (frontend / "package-lock.json").write_text(json.dumps({
        "lockfileVersion": 3,
        "packages": {
            "": {},
            "node_modules/react": {"version": "18.3.1", "license": "MIT"},
            "node_modules/vitest": {"version": "2.1.9", "license": "MIT", "dev": True},
            "node_modules/@types/node": {"version": "20.0.0"},
        },
    }))
    result = npm_inventory(tmp_path)
    assert result["count"] == 3
    by_name = {item["name"]: item for item in result["packages"]}
    assert by_name["react"]["dependency_type"] == "runtime"
    assert by_name["vitest"]["dependency_type"] == "development"
    assert by_name["@types/node"]["license"] is None
    assert result["packages_missing_license_metadata"] == ["@types/node"]


def test_collect_inventory_keeps_missing_python_metadata_explicit(tmp_path):
    (tmp_path / "requirements.txt").write_text("fieldproof-no-such-package-xyz==1.0\n")
    result = collect_inventory(tmp_path)
    assert result["python_direct_count"] == 1
    assert result["python_direct_missing_installed_metadata"] == [
        "fieldproof-no-such-package-xyz"
    ]
    assert result["python_direct_requirements"][0]["license"] is None
