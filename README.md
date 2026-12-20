# Lead Qualifier Agent

An AI agent that takes inbound leads from any form or webhook, enriches them, scores them, routes them to the right owner in your CRM, and drafts the first follow-up message, all within a second.

## Features
- **Webhook intake** (`POST /webhooks/lead`) with HMAC-SHA256 signature check, `Idempotency-Key` support and Pydantic validation (bad payloads get 422).
- **Tool-calling agent loop** with tools `enrich → score → route → draft → finish`. The model picks each step, while guardrails enforce tool order, limit steps and reject tools that aren't on the allow-list.
- **Explainable scoring.** A transparent rules model (business domain, company size, budget, intent words, phone) sets a floor, and the LLM score is clamped to within ±25 of it. Spam always scores 0.
- **CRM adapters:** HubSpot (batch upsert by email) or in-memory. GoHighLevel and Pipedrive follow the same `CRM` protocol.
- **Audit trail** in SQLite. `GET /leads?tier=hot` for a quick pipeline view.
- Works offline (deterministic planner) and with Claude or OpenAI.

## Quick start
```bash
pip install -e ".[dev]"
uvicorn leadagent.api:app --reload
curl -X POST localhost:8000/webhooks/lead -H 'content-type: application/json' \
  -d '{"name":"Dana","email":"dana@acmedental.com","budget":"$8k","message":"Need this ASAP"}'
lead-qualifier-agent examples/leads.json      # batch mode
```

## Configuration
| Env var | Purpose |
|---|---|
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | LLM planner and scorer (offline if unset) |
| `WEBHOOK_SECRET` | turns on signature verification |
| `HUBSPOT_TOKEN` | writes to HubSpot instead of memory |
| `ENRICH_URL` | your enrichment endpoint (Clearbit, Apollo or internal) |
| `BOOKING_URL` | calendar link used in hot-lead replies |

## Sample output
```
  hot 100  dana@acmedental.com          → senior-ae
 warm  68  lee@brightroof.io            → sdr-team
 cold   0  sam@gmail.com                → nurture-sequence
```

## Tests
`pytest -q` runs 5 tests: budget parsing, routing for hot, cold and spam leads, the full tool trace, signature rejection, idempotent replay and validation.
