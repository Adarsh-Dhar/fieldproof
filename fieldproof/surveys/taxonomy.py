"""Taxonomic name resolution for survey evidence.

Scope and limits — read before relying on this module:

* This resolves *names*, not identifications. A syntactically valid
  binomial is never a verified species identification, and a name match
  never proves a field record is correct.
* ``SYNONYMS`` maps well-established older combinations to the accepted
  name used in current UK usage. It is deliberately small and curated;
  it is not a complete nomenclatural database.
* ``resolve`` returns a status, never a verdict:

  ``accepted``   — name is in the supplied accepted list verbatim
  ``synonym``    — name is a known synonym; ``canonical`` holds the
                   accepted combination it maps to
  ``ambiguous``  — name could refer to more than one taxon (reserved;
                   the current snapshot contains no ambiguous mappings)
  ``unresolved`` — well-formed but not in the accepted list or synonyms
  ``malformed``  — not a usable scientific name at all

* Modules decide what to do with each status. Unresolved names always
  stay a *review* item for an ecologist; they are never silently dropped
  and never treated as errors.
"""
import re

BINOMIAL = re.compile(r"^[A-Z][a-z]+(?:\s+[a-z][a-z-]*)+$")

# Established older combinations -> currently accepted UK names.
# Limited to taxa relevant to FieldProof modules; verify against the
# relevant national checklist before adding entries.
SYNONYMS = {
    # Reptiles
    "lacerta vivipara": "zootoca vivipara",      # viviparous lizard
    # Amphibians (GCN module taxa and relatives)
    "triturus helveticus": "lissotriton helveticus",
    "triturus vulgaris": "lissotriton vulgaris",
    "mesotriton alpestris": "ichthyosaura alpestris",
    # Mammals
    "microtus amphibius": "arvicola amphibius",   # water vole
    # Lepidoptera — long-standing combinations still on old forms
    "nymphalis io": "aglais io",
    "inachis io": "aglais io",
    "nymphalis c-album": "polygonia c-album",
    "cynthia cardui": "vanessa cardui",
}


class TaxonomyProvider:
    """Versioned local taxon snapshot behind ``resolve``.

    Loaded once from ``data/taxa_snapshot.json`` — a curated snapshot
    containing accepted names, synonyms, common names, rank and
    provenance, plus the module-level ``SYNONYMS`` table as a fallback.
    There is no network dependency and no background refresh: a
    ``refresh`` is a manual, reviewed data update. The snapshot carries
    ``taxon_id: null`` pending a licensed identifier source (e.g. the
    GBIF Backbone Taxonomic Database, whose data is CC0).
    """

    def __init__(self, path=None):
        import json
        from pathlib import Path
        self.path = Path(path) if path else (
            Path(__file__).with_name("data") / "taxa_snapshot.json")
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
        self.meta = data.get("meta") or {}
        self.taxa = data.get("taxa") or []
        self._accepted = {_norm(t["scientific_name"]): t
                          for t in self.taxa}
        self._synonyms = dict(SYNONYMS)
        self._synonyms.update({
            _norm(s): _norm(t["scientific_name"])
            for t in self.taxa for s in t.get("synonyms") or []})

    @property
    def version(self):
        return self.meta.get("version") or "unversioned"

    def accepted_names(self):
        return {t["scientific_name"] for t in self.taxa}

    def lookup(self, name):
        """Return the snapshot record for a name, or None."""
        key = _norm(name)
        if key in self._accepted:
            return self._accepted[key]
        canon = self._synonyms.get(key)
        return self._accepted.get(canon) if canon else None


_PROVIDER = None


def provider():
    """The process-wide taxonomy provider (lazy-loaded snapshot)."""
    global _PROVIDER
    if _PROVIDER is None:
        _PROVIDER = TaxonomyProvider()
    return _PROVIDER


def _norm(name) -> str:
    return " ".join(str(name or "").strip().lower().split())


def resolve(name, accepted=None):
    """Classify a recorded taxon name.

    ``accepted`` is an optional iterable of accepted scientific names for
    the module (e.g. a module's NATIVE set). When omitted, only synonym
    resolution and binomial format are checked.
    """
    raw = str(name or "").strip()
    key = _norm(raw)
    if not key:
        return {"status": "malformed", "input": raw, "canonical": None}
    canon = provider()._synonyms.get(key)
    accepted_norm = {_norm(a): a for a in (accepted or ())}
    if accepted_norm:
        if key in accepted_norm:
            return {"status": "accepted", "input": raw,
                    "canonical": accepted_norm[key]}
        # A synonym whose canonical form is accepted resolves cleanly,
        # reported in the accepted list's own capitalisation.
        if canon and _norm(canon) in accepted_norm:
            return {"status": "synonym", "input": raw,
                    "canonical": accepted_norm[_norm(canon)]}
        if not BINOMIAL.match(raw):
            return {"status": "malformed", "input": raw, "canonical": None}
        return {"status": "unresolved", "input": raw, "canonical": None}
    if canon:
        return {"status": "synonym", "input": raw, "canonical": canon}
    if not BINOMIAL.match(raw):
        return {"status": "malformed", "input": raw, "canonical": None}
    return {"status": "unresolved", "input": raw, "canonical": None}


def is_usable_name(name, accepted=None):
    """True when the name is accepted, a resolvable synonym, or at least a
    well-formed binomial. Used for plausibility checks only."""
    return resolve(name, accepted)["status"] in ("accepted", "synonym",
                                                 "unresolved")
