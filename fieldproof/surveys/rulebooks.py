"""Per-module rulebooks. The NBW file stays where it always was."""
import yaml


def load_rulebook(module_id: str) -> dict:
    from .. import config
    from .registry import DEFAULT_ID, get_module
    module = get_module(module_id)
    # FIELDPROOF_RULEBOOK has always overridden the NBW rulebook; keep that.
    path = config.RULEBOOK if module.id == DEFAULT_ID else module.rulebook_path
    data = yaml.safe_load(path.read_text())
    meta = data.get("meta", {})
    if module.id != DEFAULT_ID:
        if meta.get("module_id") != module.id:
            raise ValueError(f"{path.name} does not belong to {module.id}")
        for rule in data["rules"]:
            rule.setdefault("source", meta["default_source"])
            rule.setdefault("verification_status", meta["verification_status"])
    return data


def find_rule(module_id: str, rule_id: str) -> dict:
    return next((r for r in load_rulebook(module_id)["rules"]
                 if r["id"] == rule_id), {"error": "unknown rule"})
