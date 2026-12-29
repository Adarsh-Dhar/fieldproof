"""The contract every survey-method module implements."""
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable, Mapping


@dataclass(frozen=True)
class TableSpec:
    """One source CSV and how its rows become evidence records."""
    kind: str                       # store kind, e.g. "survey", "sample"
    filename: str
    required: frozenset             # canonical columns that must exist
    aliases: Mapping | None = None  # None = ingest.COLUMN_ALIASES[kind]
    optional: bool = False


@dataclass(frozen=True)
class SurveyModule:
    id: str
    display_name: str
    survey_type: str                # value kept in project.json
    method: str
    taxa: tuple
    rulebook_path: Path
    tables: tuple
    check_functions: Mapping[str, Callable]
    validation_status: str
    # Regex fragment naming the module's taxa, for the absence guardrail.
    taxon_pattern: str
    jurisdiction: str = "England"
    timezone: str = "Europe/London"
    agent_context: str = ""
    guidance_sources: tuple = ()
    geo_layers: tuple = ("boundary",)
    # False until season/effort/protocol rules are sourced and reviewed.
    protocol_rules_encoded: bool = False
    experimental: bool = True
    generic_query_terms: frozenset = field(default_factory=frozenset)

    @property
    def enabled_for_new_projects(self) -> bool:
        if not self.experimental:
            return True
        return os.getenv("FIELDPROOF_EXPERIMENTAL_MODULES", "0") == "1"

    @property
    def record_kinds(self) -> tuple:
        return tuple(t.kind for t in self.tables)
