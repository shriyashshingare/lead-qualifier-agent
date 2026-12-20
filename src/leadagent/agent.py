"""Tool-calling agent loop: the model chooses the next tool until it emits `finish`.

Guardrails: max steps, an allow-list of tools, a fixed order (enrich before score,
score before route), and a rule-based floor so the model can't score obvious spam high.
"""
from __future__ import annotations

import json
from dataclasses import asdict

from .llm import get_llm, parse_json
from .tools import ROUTING, Lead, draft_followup, enrich, get_crm, rule_score, tier_for

SYSTEM = """You qualify inbound B2B leads. Tools:
- enrich: look up company by email domain
- score: return {"score": 0-100, "reasons": [..]} judging fit, budget, authority, urgency
- route: send to CRM owner
- draft: write a follow-up message
- finish
Reply with JSON: {"tool": "<name>", "args": {...}}. Call each tool once, in order."""

ORDER = ["enrich", "score", "route", "draft", "finish"]
MAX_STEPS = 8


def _offline(system: str, prompt: str) -> str:
    state = json.loads(prompt.split("STATE:", 1)[1])
    done = state["done"]
    nxt = next(t for t in ORDER if t not in done)
    args = {}
    if nxt == "score":
        lead = Lead(**{k: state["lead"][k] for k in Lead.__dataclass_fields__})
        s, why = rule_score(lead)
        args = {"score": s, "reasons": why}
    return json.dumps({"tool": nxt, "args": args})


def run(lead: Lead, crm=None) -> dict:
    llm = get_llm(_offline)
    crm = crm or get_crm()
    done: list[str] = []
    trace: list[dict] = []
    result: dict = {}
    for _ in range(MAX_STEPS):
        prompt = "STATE:" + json.dumps({"lead": asdict(lead), "done": done})
        try:
            step = parse_json(llm.complete(SYSTEM, prompt, json_mode=True))
        except ValueError:
            step = json.loads(_offline(SYSTEM, prompt))
        tool, args = step.get("tool"), step.get("args", {}) or {}
        expected = next(t for t in ORDER if t not in done)
        if tool != expected:  # enforce order; never trust the model to skip steps
            trace.append({"tool": tool, "rejected": f"expected {expected}"})
            tool, args = expected, json.loads(_offline(SYSTEM, prompt))["args"]
        if tool == "enrich":
            lead.enrichment = enrich(lead)
        elif tool == "score":
            floor, why = rule_score(lead)
            model_score = int(args.get("score", floor))
            # spam stays 0; otherwise keep the model within ±25 of the transparent rules
            lead.score = 0 if floor == 0 and why else max(floor - 25, min(floor + 25, model_score))
            lead.reasons = list(args.get("reasons") or why)
            lead.tier = tier_for(lead.score)
        elif tool == "route":
            owner = ROUTING[lead.tier or "cold"]
            result["crm_id"] = crm.upsert(lead, owner)
            result["owner"] = owner
        elif tool == "draft":
            result["followup"] = draft_followup(lead)
        trace.append({"tool": tool})
        done.append(tool)
        if tool == "finish":
            break
    return {"score": lead.score, "tier": lead.tier, "reasons": lead.reasons,
            "enrichment": lead.enrichment, **result, "trace": trace, "provider": llm.name}
