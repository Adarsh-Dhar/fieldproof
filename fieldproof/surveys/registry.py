"""Explicit registry. Modules are never imported from project metadata."""
from .. import store
from .modules.badgers import MODULE as BADGERS
from .modules.breeding_birds import MODULE as BIRDS
from .modules.butterfly_transects import MODULE as BFT
from .modules.dormice import MODULE as DORMICE
from .modules.freshwater_fish import MODULE as FISH
from .modules.gcn_edna import MODULE as GCN_EDNA
from .modules.macroinvertebrates import MODULE as MACRO
from .modules.nbw import MODULE as NBW
from .modules.otters import MODULE as OTTERS
from .modules.pollinators import MODULE as POLLINATORS
from .modules.reptiles import MODULE as REPTILES
from .modules.water_voles import MODULE as VOLES

MODULES = {m.id: m for m in (
    NBW, GCN_EDNA, REPTILES, BIRDS, BADGERS, DORMICE, OTTERS, VOLES,
    BFT, POLLINATORS, FISH, MACRO)}
DEFAULT_ID = NBW.id
BY_SURVEY_TYPE = {m.survey_type: m.id for m in MODULES.values()}


def get_module(module_id: str):
    try:
        return MODULES[module_id]
    except KeyError:
        raise ValueError(f"Unsupported survey module: {module_id!r}")


def module_for_meta(meta: dict):
    """Resolve a project.json. Legacy files (no module id) map by survey_type."""
    meta = meta or {}
    survey_type = str(meta.get("survey_type") or "").strip()
    module_id = str(meta.get("survey_module_id") or "").strip()
    if not module_id:
        if survey_type and survey_type not in BY_SURVEY_TYPE:
            raise ValueError(
                f"Unsupported survey_type {survey_type!r}: FieldProof audits "
                f"{', '.join(sorted(BY_SURVEY_TYPE))} projects only")
        return get_module(BY_SURVEY_TYPE.get(survey_type, DEFAULT_ID))
    module = get_module(module_id)
    if survey_type and survey_type != module.survey_type:
        raise ValueError(f"survey_type {survey_type!r} does not match "
                         f"survey module {module.id}")
    return module


def module_for_run(run: str):
    """The module frozen into this run's snapshot at ingestion."""
    return module_for_meta(store.get(run, "meta", "project") or {})


def list_modules():
    return list(MODULES.values())


def _methodology_status(m, quality: dict) -> str:
    """How completely the module's methodology rules are encoded.

    ``implemented`` requires every methodology-category rule in the
    rulebook to be encoded; explicit ``not_assessed`` or partially encoded
    rules make the status ``partial`` so remaining protocol gaps stay
    visible to judges. The NBW module uses the legacy rules.yaml schema
    (no categories); there ``missing_information`` is the unassessed
    analogue and ``protocol_rules_encoded`` is the module-level flag.
    """
    from .rulebooks import load_rulebook
    if m.id == DEFAULT_ID:
        if not m.protocol_rules_encoded:
            return "not_implemented"
        rules = load_rulebook(m.id).get("rules") or []
        if any(r.get("rule_type") == "missing_information" for r in rules):
            return "partial"
        return "implemented"
    encoded = quality["methodology_encoded_rules"]
    total = quality["methodology_rules"]
    if encoded == 0:
        return "not_implemented"
    return "partial" if encoded < total else "implemented"


def serialize(m) -> dict:
    """Public description. Never includes server file paths."""
    from .rulebooks import load_rulebook, rulebook_quality
    meta = load_rulebook(m.id).get("meta", {})
    quality = rulebook_quality(m.id)
    methodology_status = _methodology_status(m, quality)
    if quality["unresolved_source_rules"] or quality["validation_problems"]:
        source_status = "partial"
    elif quality["external_source_rules"]:
        source_status = "complete"
    else:
        source_status = "not_applicable"
    return {
        "id": m.id, "display_name": m.display_name,
        "survey_type": m.survey_type, "jurisdiction": m.jurisdiction,
        "timezone": m.timezone, "method": m.method, "taxa": list(m.taxa),
        "validation_status": m.validation_status,
        "enabled_for_new_projects": m.enabled_for_new_projects,
        # Derived from actual rulebook coverage — a static "True" would
        # claim protocol completeness the rulebook does not have. NBW
        # keeps its own module-level flag (legacy rules.yaml schema).
        "protocol_rules_encoded": (
            m.protocol_rules_encoded if m.id == DEFAULT_ID else
            bool(quality["methodology_rules"])
            and quality["methodology_encoded_rules"]
            == quality["methodology_rules"]),
        "evidence_integrity_checks_status": "implemented",
        "methodology_checks_status": methodology_status,
        "source_coverage_status": source_status,
        "required_files": [t.filename for t in m.tables if not t.optional],
        "optional_files": [t.filename for t in m.tables if t.optional],
        "required_columns": {t.filename: sorted(t.required) for t in m.tables},
        "geo_layers": [f"{n}.geojson" for n in m.geo_layers],
        "rulebook": meta.get("name", ""),
        "guidance_sources": list(m.guidance_sources),
    }
