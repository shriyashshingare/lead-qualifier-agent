import hashlib
import hmac
import json
import os

os.environ["LLM_PROVIDER"] = "offline"
os.environ["LEADS_DB"] = ":memory:"

from fastapi.testclient import TestClient

from leadagent.agent import run
from leadagent.tools import Lead, MemoryCRM, budget_value

HOT = dict(name="Dana Ruiz", email="dana@acmedental.com", phone="+1 555 0100",
           budget="$8k", message="We need an AI receptionist ASAP, ready to start this month.")
COLD = dict(name="Sam", email="sam@gmail.com", message="just browsing")
SPAM = dict(name="X", email="x@spam.biz", budget="$50,000",
            message="We offer SEO services and backlinks, ready to start")


def test_budget_parsing():
    assert budget_value("$8k") == 8000
    assert budget_value("5,000 - 10,000 USD") == 10000
    assert budget_value(None) == 0


def test_hot_lead_routed_to_ae():
    crm = MemoryCRM()
    r = run(Lead(**HOT), crm)
    assert r["tier"] == "hot" and r["owner"] == "senior-ae"
    assert r["enrichment"]["company"] == "Acme Dental Group"
    assert "calendar" in r["followup"]
    assert crm.records["dana@acmedental.com"]["tier"] == "hot"
    assert [t["tool"] for t in r["trace"]] == ["enrich", "score", "route", "draft", "finish"]


def test_cold_and_spam():
    assert run(Lead(**COLD))["tier"] == "cold"
    s = run(Lead(**SPAM))
    assert s["score"] == 0 and s["owner"] == "nurture-sequence"


def test_webhook_signature_and_idempotency(monkeypatch):
    monkeypatch.setenv("WEBHOOK_SECRET", "s3cret")
    from leadagent.api import app
    c = TestClient(app)
    raw = json.dumps(HOT).encode()
    sig = hmac.new(b"s3cret", raw, hashlib.sha256).hexdigest()
    assert c.post("/webhooks/lead", content=raw, headers={"x-signature": "bad"}).status_code == 401
    h = {"x-signature": f"sha256={sig}", "idempotency-key": "abc",
         "content-type": "application/json"}
    first = c.post("/webhooks/lead", content=raw, headers=h).json()
    again = c.post("/webhooks/lead", content=raw, headers=h).json()
    assert first["tier"] == "hot" and again["duplicate"] is True
    assert c.get("/leads", params={"tier": "hot"}).json()[0]["email"] == HOT["email"]


def test_validation_rejects_bad_email(monkeypatch):
    monkeypatch.delenv("WEBHOOK_SECRET", raising=False)
    from leadagent.api import app
    r = TestClient(app).post("/webhooks/lead", json={**COLD, "email": "not-an-email"})
    assert r.status_code == 422
