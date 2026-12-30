"""Per-module rulebooks and verification paths."""

import yaml

from .. import config
from .registry import DEFAULT_ID, get_module


def rulebook_path(module_id: str):
    """Resolve the actual deployed rulebook file."""
    module = get_module(module_id)

    if module.id == DEFAULT_ID:
        return config.RULEBOOK.resolve()

    return module.rulebook_path.resolve()


def load_rulebook(module_id: str) -> dict:
    """Load the survey-specific rulebook."""
    module = get_module(module_id)
    path = rulebook_path(module_id)

    data = yaml.safe_load(path.read_text(encoding="utf-8"))

    meta = data.get("meta", {})

    if module.id != DEFAULT_ID:
        if meta.get("module_id") != module.id:
            raise ValueError(
                f"{path.name} does not belong to {module.id}"
            )

        for rule in data["rules"]:
            rule.setdefault(
                "source",
                meta["default_source"]
            )

            rule.setdefault(
                "verification_status",
                meta["verification_status"]
            )

    return data


def find_rule(module_id: str, rule_id: str) -> dict:
    return next(
        (
            rule
            for rule in load_rulebook(module_id)["rules"]
            if rule["id"] == rule_id
        ),
        {"error": "unknown rule"},
    )
