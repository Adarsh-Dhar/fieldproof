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
    canon = SYNONYMS.get(key)
    accepted_norm = {_norm(a): a for a in (accepted or ())}
    if accepted_norm:
        if key in accepted_norm:
            return {"status": "accepted", "input": raw,
                    "canonical": accepted_norm[key]}
        # A synonym whose canonical form is accepted resolves cleanly,
        # reported in the accepted list's own capitalisation.
        canon = SYNONYMS.get(key)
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
