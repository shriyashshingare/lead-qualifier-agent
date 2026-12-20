"""Tools the agent can call: enrichment, scoring, CRM routing, follow-up drafting."""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from typing import Any, Protocol

import httpx

FREE_MAIL = {"gmail.com", "yahoo.com", "hotmail.com", "outlook.com", "icloud.com", "aol.com"}

# Offline enrichment table; swap for Clearbit/Apollo via ENRICH_URL in production.
DEMO_COMPANIES = {
    "acmedental.com": {"company": "Acme Dental Group", "industry": "Healthcare",
                       "employees": 120, "country": "US"},
    "brightroof.io": {"company": "BrightRoof", "industry": "Home Services",
                      "employees": 35, "country": "US"},
    "tinyshop.co": {"company": "TinyShop", "industry": "Retail", "employees": 3, "country": "UK"},
}


@dataclass
class Lead:
    name: str
    email: str
    message: str
    company: str | None = None
    phone: str | None = None
    budget: str | None = None
    source: str = "web_form"
    enrichment: dict[str, Any] = field(default_factory=dict)
    score: int | None = None
    tier: str | None = None
    reasons: list[str] = field(default_factory=list)


def domain_of(email: str) -> str:
    return email.rsplit("@", 1)[-1].lower().strip()


def enrich(lead: Lead) -> dict:
    d = domain_of(lead.email)
    if d in FREE_MAIL:
        return {"domain": d, "free_email": True}
    if url := os.getenv("ENRICH_URL"):
        r = httpx.get(url, params={"domain": d}, timeout=10)
        r.raise_for_status()
        return {"domain": d, "free_email": False, **r.json()}
    return {"domain": d, "free_email": False, **DEMO_COMPANIES.get(d, {})}


def budget_value(text: str | None) -> float:
    if not text:
        return 0.0
    nums = [float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*\.?\d*", text)]
    if not nums:
        return 0.0
    mult = 1000 if re.search(r"\d\s*k\b", text.lower()) else 1
    return max(nums) * mult


INTENT = re.compile(r"\b(asap|urgent|this (week|month)|ready to|budget|quote|pricing|demo|"
                    r"start|hire|need)\b", re.I)
SPAM = re.compile(r"\b(seo services|backlinks|crypto|loan offer|guest post)\b", re.I)


def rule_score(lead: Lead) -> tuple[int, list[str]]:
    """Transparent baseline score (0-100), used offline and as an LLM sanity floor."""
    s, why = 0, []
    e = lead.enrichment
    if SPAM.search(lead.message):
        return 0, ["spam pattern in message"]
    if not e.get("free_email"):
        s += 20
        why.append("business email domain")
    if (emp := e.get("employees", 0)) >= 20:
        s += 20
        why.append(f"{emp} employees")
    elif emp:
        s += 8
    b = budget_value(lead.budget)
    if b >= 5000:
        s += 25
        why.append(f"budget ≈ ${b:,.0f}")
    elif b >= 1000:
        s += 12
        why.append(f"budget ≈ ${b:,.0f}")
    hits = {m.group(0).lower() for m in INTENT.finditer(lead.message)}
    if hits:
        s += min(25, 8 * len(hits))
        why.append("buying intent: " + ", ".join(sorted(hits)))
    if lead.phone:
        s += 10
        why.append("phone provided")
    return min(s, 100), why


def tier_for(score: int) -> str:
    return "hot" if score >= 70 else "warm" if score >= 40 else "cold"


class CRM(Protocol):
    def upsert(self, lead: Lead, owner: str) -> str: ...


class MemoryCRM:
    def __init__(self) -> None:
        self.records: dict[str, dict] = {}

    def upsert(self, lead: Lead, owner: str) -> str:
        key = lead.email.lower()
        self.records[key] = {"name": lead.name, "email": lead.email, "score": lead.score,
                             "tier": lead.tier, "owner": owner, **lead.enrichment}
        return key


class HubSpotCRM:
    def __init__(self, token: str):
        self.token = token

    def upsert(self, lead: Lead, owner: str) -> str:
        r = httpx.post(
            "https://api.hubapi.com/crm/v3/objects/contacts/batch/upsert",
            headers={"Authorization": f"Bearer {self.token}"},
            json={"inputs": [{"idProperty": "email", "id": lead.email, "properties": {
                "email": lead.email, "firstname": lead.name.split()[0],
                "company": lead.enrichment.get("company", lead.company or ""),
                "hs_lead_status": lead.tier.upper() if lead.tier else "NEW",
                "lead_score_ai": str(lead.score)}}]}, timeout=15)
        r.raise_for_status()
        return r.json()["results"][0]["id"]


def get_crm() -> CRM:
    return HubSpotCRM(t) if (t := os.getenv("HUBSPOT_TOKEN")) else MemoryCRM()


ROUTING = {"hot": "senior-ae", "warm": "sdr-team", "cold": "nurture-sequence"}


def draft_followup(lead: Lead) -> str:
    first = lead.name.split()[0]
    company = lead.enrichment.get("company") or lead.company or "your team"
    if lead.tier == "hot":
        return (f"Hi {first}, thanks for reaching out about {company}'s project. "
                f"I have time tomorrow for a 20-minute call. Here's my calendar: "
                f"{os.getenv('BOOKING_URL', 'https://cal.example.com/intro')}")
    if lead.tier == "warm":
        return (f"Hi {first}, thanks for your message. Could you share your timeline and the "
                f"outcome you're aiming for? I'll send a tailored proposal for {company}.")
    return f"Hi {first}, thanks for getting in touch. Here are a few resources to get started."
