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
                    kind = ("absence" if re.match(r"No\b", s) else "presence" if "recorded" in s
                            else "impact" if "impact" in s else None)
                    if kind:
                        claims.append({"quote": s, "page": p["page"], "type": kind, "species_group": "bats"})
            return {"claims": claims}
        if "Judge ONE claim" in system:
            bad = [f for f in d["findings"] if f["severity"] in ("critical", "high")]
            verdict = ("not_supported" if bad and d["claim"]["type"] != "presence"
                       else "partly_supported" if bad else "supported")
            return {"claim_id": d["claim_id"], "verdict": verdict, "evidence_for": [],
                    "evidence_against": [], "missing": [f["message"] for f in bad],
                    "reasoning": "Scripted placeholder based on the presence of serious findings."}
        if "Try to break the verdict" in system:
            return {"accept": True}
        if "one action for every finding" in system:
            return {"actions": []}
        return {"summary": f"{len(d['findings'])} finding(s); see the list above.", "affected_claim_ids": []}
