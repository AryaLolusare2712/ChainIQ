"""Provider boundary. The model can select evidence and advice, never SQL or factual text."""
import json

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .config import settings


class Plan(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    highlights: list[str] = Field(max_length=3)
    actions: list[int] = Field(max_length=2)


class Gemini:
    def __init__(self, transport=None):
        self.transport = transport

    def plan(self, intent, evidence):
        refs = {r["ref"] for r in evidence.facts + evidence.predictions}
        default = Plan(highlights=[r["ref"] for r in (evidence.predictions + evidence.facts)[:2]],
                       actions=list(range(min(2, len(evidence.options)))))
        key = settings.gemini_api_key
        if not key or not key.get_secret_value():
            return default, "local_no_key"
        if not refs:
            return default, "no_evidence"
        context = {"evidence": [
            {"id": r["ref"], "kind": kind, "signals": r.get("signals", {})}
            for kind, rows in [("observation", evidence.facts), ("model_estimate", evidence.predictions)] for r in rows],
            "permitted_advice": [dict(id=i, **a) for i, a in enumerate(evidence.options)]}
        payload = {"systemInstruction": {"parts": [{"text": "Prioritize the supplied operational evidence for this report. "
                   "Select up to three evidence IDs and up to two relevant advice IDs. Prefer actionable signals. "
                   "Return only the requested JSON. Never infer missing observations."}]},
                   "contents": [{"role":"user","parts":[{"text": json.dumps(context)}]}],
                   "generationConfig": {"responseMimeType":"application/json", "responseJsonSchema": Plan.model_json_schema()}}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{settings.gemini_model}:generateContent"
        try:
            with httpx.Client(timeout=15, transport=self.transport) as client:
                response = client.post(url, headers={"x-goog-api-key": key.get_secret_value()}, json=payload)
            response.raise_for_status()
            candidate = response.json()["candidates"][0]
            if candidate.get("finishReason") != "STOP":
                return default, "local_provider_unavailable"
            parts = candidate["content"]["parts"]
            plan = Plan.model_validate_json("".join(p["text"] for p in parts if not p.get("thought")))
            if (any(item not in refs for item in plan.highlights)
                    or any(i < 0 or i >= len(evidence.options) for i in plan.actions)):
                return default, "local_invalid_output"
            return plan, "gemini"
        except httpx.HTTPError:
            return default, "local_provider_unavailable"
        except (KeyError, IndexError, TypeError, ValueError, ValidationError):
            return default, "local_invalid_output"


def provider():
    return Gemini()

