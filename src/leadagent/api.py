"""Webhook intake with HMAC signature check, idempotency and an audit log in SQLite."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import sqlite3
import time

from fastapi import FastAPI, Header, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field, ValidationError

from .agent import run
from .tools import Lead, MemoryCRM, get_crm

app = FastAPI(title="Lead Qualifier Agent", version="1.0.0")
db = sqlite3.connect(os.getenv("LEADS_DB", "leads.db"), check_same_thread=False)
db.execute("""CREATE TABLE IF NOT EXISTS leads(
  idem TEXT PRIMARY KEY, email TEXT, tier TEXT, score INT, result TEXT, ts REAL)""")
crm = get_crm()


class LeadIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: EmailStr
    message: str = Field(max_length=5000)
    company: str | None = None
    phone: str | None = None
    budget: str | None = None
    source: str = "web_form"


def verify(raw: bytes, signature: str | None) -> None:
    secret = os.getenv("WEBHOOK_SECRET")
    if not secret:
        return
    expected = hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    if not signature or not hmac.compare_digest(expected, signature.removeprefix("sha256=")):
        raise HTTPException(401, "bad signature")


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/webhooks/lead")
async def intake(request: Request, x_signature: str | None = Header(None),
                 idempotency_key: str | None = Header(None)) -> dict:
    raw = await request.body()
    verify(raw, x_signature)
    try:
        body = LeadIn.model_validate_json(raw)
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False)) from e
    idem = idempotency_key or hashlib.sha256(raw).hexdigest()
    if row := db.execute("SELECT result FROM leads WHERE idem=?", (idem,)).fetchone():
        return {**json.loads(row[0]), "duplicate": True}
    result = run(Lead(**body.model_dump()), crm)
    db.execute("INSERT INTO leads VALUES (?,?,?,?,?,?)",
               (idem, body.email, result["tier"], result["score"], json.dumps(result), time.time()))
    db.commit()
    return result


@app.get("/leads")
def leads(tier: str | None = None) -> list[dict]:
    q, args = "SELECT email, tier, score, ts FROM leads", ()
    if tier:
        q, args = q + " WHERE tier=?", (tier,)
    return [dict(zip(["email", "tier", "score", "ts"], r))
            for r in db.execute(q + " ORDER BY score DESC", args)]


@app.get("/crm")
def crm_records() -> dict:
    return crm.records if isinstance(crm, MemoryCRM) else {"detail": "external CRM"}
