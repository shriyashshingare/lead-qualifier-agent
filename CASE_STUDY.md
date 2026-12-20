# Case Study — Lead Qualifier Agent

**Upwork job type:** AI agent / sales automation / CRM integration (HubSpot, GoHighLevel)
**Typical brief:** "Build an AI agent that qualifies our inbound leads, updates the CRM and replies fast."

## Problem
Agencies and service businesses lose deals by replying slowly. Reps waste time on spam and tire-kickers, and CRM data gets entered by hand and inconsistently.

## Solution
A webhook-driven agent that enriches each lead, scores it with reasons, routes it (hot → senior AE, warm → SDR, cold → nurture), upserts the CRM record and drafts the first reply, so the response goes out in seconds instead of hours.

## Engineering highlights
- **Agent with guardrails.** The LLM chooses tools, but the code enforces order and limits steps, and it clamps the model's score to a transparent rules baseline. That makes the agent auditable and hard to fool with prompt injection hidden in a lead message.
- **Production webhook hygiene:** HMAC signatures, idempotency keys, schema validation and an SQLite audit log.
- **Swappable adapters** for the LLM, CRM and enrichment, so the same core works for HubSpot, GHL or a client's own stack.

## Demo results
- Sample batch: 1 hot, 1 warm and 1 cold lead, each routed correctly with readable reasons.
- Spam containing a "$50,000 budget" still scores 0.
- 5 automated tests, all offline.

## Stack
Python, FastAPI, Pydantic, SQLite, httpx, HubSpot API, Claude/OpenAI, Docker, GitHub Actions
