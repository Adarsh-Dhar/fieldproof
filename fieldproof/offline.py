"""A scripted stand-in for Gemini so the whole graph runs without credentials.

It follows fixed text rules. It proves the plumbing works and says nothing about audit quality.
"""
import json
import re

from google.adk.models import BaseLlm, LlmResponse
from google.genai import types


class OfflineModel(BaseLlm):
    model: str = "offline-script"

    async def generate_content_async(self, req, stream=False):
        system = str(req.config.system_instruction)
        data = next(json.loads(p.text) for c in req.contents for p in c.parts
                    if p.text and p.text.lstrip().startswith("{"))
        result = self.answer(system, data)
        if "set_model_response" in req.tools_dict:
            part = types.Part(function_call=types.FunctionCall(name="set_model_response", args=result))
        else:
            part = types.Part(text=json.dumps(result))
        yield LlmResponse(content=types.Content(role="model", parts=[part]))

    def answer(self, system: str, d: dict) -> dict:
        if "Extract every checkable claim" in system:
            claims = []
            for p in d["pages"]:
                for s in re.split(r"(?<=\.)\s+|\n+", p["text"]):
                    s = s.strip()
                    if s.startswith("#") or not s:
                        continue
                    kind = self._claim_type(s, system)
                    if kind:
                        claims.append({"quote": s, "page": p["page"],
                                       "source_locator": p.get("locator", ""),
                                       "type": kind,
                                       "species_group": self._group(system), "claim_id": "",
                                       "source_file_id": "", "start_offset": -1,
                                       "end_offset": -1})
            return {"claims": claims, "limitations": [], "deviations": []}
        if "Judge ONE claim" in system:
            bad = [f for f in d["findings"] if f["severity"] in ("critical", "high")]
            ctype = d["claim"]["type"]
            verdict = ("not_supported" if bad and ctype != "presence"
                       else "partly_supported" if bad else "supported")
            # cite real-looking evidence so the workflow guard can validate it:
            # the claim's own report page plus any observation IDs it mentions
            page_ev = f"DOC-p{d['claim']['page']}"
            mentioned = re.findall(r"\bOBS-\d+\b", d["claim"]["quote"])
            return {"claim_id": d["claim_id"], "verdict": verdict,
                    "evidence_for": [page_ev] + mentioned,
                    "evidence_against": [], "missing": [f["message"] for f in bad],
                    "reasoning": "Scripted placeholder based on the presence of "
                                 "serious findings."}
        if "Try to break the verdict" in system:
            return {"accept": True}
        if "one action for every finding" in system or "exactly one action" in system:
            actions = []
            for f in d.get("findings", []):
                ftype = {"coverage": "arrange_documentation", "timing": "additional_survey",
                         "methodology": "arrange_documentation",
                         "integrity": "supply_evidence", "claim": "correct_wording"}.get(
                    f.get("node"), "expert_review")
                actions.append({"finding_id": f["id"], "type": ftype,
                                "priority": f.get("severity", "medium"),
                                "description": f"Resolve: {f['message'][:120]}",
                                "depends_on": [], "earliest_date": "",
                                "closing_test": "Re-audit shows the finding resolved."})
            return {"actions": actions}
        return {"summary": f"{len(d['findings'])} finding(s); see the list above.",
                "affected_claim_ids": []}

    @staticmethod
    def _group(system: str) -> str:
        found = re.search(r"Survey module id: ([\w.]+)", system)
        return found.group(1).rstrip(".") if found else "bats"

    @staticmethod
    def _claim_type(s: str, system: str = "") -> str | None:
        low = s.lower()
        found = re.search(r"Survey module id: ([\w.]+)", system)
        if found:
            from .surveys.registry import get_module
            from .workflow import absence_pattern
            pattern = get_module(found.group(1).rstrip(".")).taxon_pattern
            if absence_pattern(pattern).search(low):
                return "species_absence"
            if re.match(r"no\b", low) and re.search(
                    rf"{pattern}|recorded|observed|detected", low):
                return "absence"
        if re.search(r"no bats? (are|is|'?re) (present|on (the|this|a) site|using|"
                     r"inhabiting|occur)|absence of bats?|bats? (are|is) absent|"
                     r"no chiroptera|bat[- ]free", low):
            return "species_absence"
        if re.match(r"no\b", low) and re.search(r"bat|recorded|observed|detected", low):
            return "absence"
        if "impact" in low:
            return "impact"
        if "recorded" in low or "observed" in low or "detected" in low:
            return "presence"
        if re.search(r"survey|method|walkover|route|visit", low):
            return "method"
        return None
