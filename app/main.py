"""ZeroDay: FastAPI backend. Run: uvicorn app.main:app"""
import os
import re
import time
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import abdm, db, extractor, llm

STATIC = Path(__file__).parent / "static"
CLIENT_RE = re.compile(r"^[A-Za-z0-9-]{8,64}$")
RETENTION_DAYS = int(os.getenv("RETENTION_DAYS", "7"))
RATE_LIMIT = int(os.getenv("RATE_LIMIT_PER_MIN", "30"))  # /api/parse calls per IP per minute
_hits = defaultdict(deque)


@asynccontextmanager
async def lifespan(_app):
    db.init()
    db.purge_old(RETENTION_DAYS)
    yield


app = FastAPI(title="ZeroDay", version="0.2.0", lifespan=lifespan)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    resp = await call_next(request)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = "default-src 'self'; frame-ancestors 'none'"
    if request.url.path.startswith("/api/"):
        resp.headers["Cache-Control"] = "no-store"  # health data must not be cached
    return resp


def rate_limit(request: Request):
    """Protects the optional LLM key (and the disk) from abuse on a public link."""
    ip = request.client.host if request.client else "unknown"
    now = time.monotonic()
    hits = _hits[ip]
    while hits and now - hits[0] > 60:
        hits.popleft()
    if len(hits) >= RATE_LIMIT:
        raise HTTPException(429, "Too many requests. Wait a minute and try again.")
    hits.append(now)
    if len(_hits) > 5000:  # keep memory bounded
        for k in [k for k, q in _hits.items() if not q or now - q[-1] > 60]:
            del _hits[k]


def client_id(x_client_id: str | None = Header(default=None)):
    if not x_client_id or not CLIENT_RE.match(x_client_id):
        raise HTTPException(400, "Missing or invalid X-Client-Id header")
    return x_client_id


class ParseIn(BaseModel):
    transcript: str = Field(min_length=3, max_length=4000)
    language: str = Field(default="auto", max_length=10)
    save: bool = True


@app.get("/api/status")
def status():
    on = llm.enabled()
    return {"ok": True, "ai_enabled": on, "retention_days": RETENTION_DAYS,
            "mode": "Rules + AI" if on else "Offline rules (LLM key not set)"}


@app.post("/api/parse", dependencies=[Depends(rate_limit)])
def parse(body: ParseIn, x_client_id: str | None = Header(default=None)):
    text = body.transcript.strip()
    if len(text) < 3:
        raise HTTPException(422, "Note is too short")
    rec, source, warnings = extractor.extract(text), "rules", []
    if llm.enabled():
        try:
            rec = extractor.merge(rec, llm.extract(text, list(extractor.SYMPTOMS)))
            source = "rules+llm"
        except Exception as exc:  # network, quota, bad JSON: never block the health worker
            warnings.append(f"AI extraction failed ({type(exc).__name__}). Used offline rules instead.")
    else:
        warnings.append("LLM key not set. Using offline rules.")
    rec = extractor.finalize(rec)
    record_id = None
    if body.save:
        if x_client_id and CLIENT_RE.match(x_client_id):
            record_id = db.save(x_client_id, text, body.language, source, rec)
        else:
            warnings.append("Not saved: this browser did not send a valid id.")
    return {"id": record_id, "source": source, "warnings": warnings, "record": rec}


@app.get("/api/records")
def records(limit: int = 20, cid: str = Depends(client_id)):
    return db.list_records(cid, min(max(limit, 1), 100))


@app.get("/api/records/{record_id}")
def record(record_id: int, cid: str = Depends(client_id)):
    row = db.get(cid, record_id)
    if not row:
        raise HTTPException(404, "Record not found")
    return row


@app.get("/api/records/{record_id}/abdm")
def record_abdm(record_id: int, cid: str = Depends(client_id)):
    row = db.get(cid, record_id)
    if not row:
        raise HTTPException(404, "Record not found")
    return abdm.build_bundle(row)


@app.delete("/api/records/{record_id}")
def delete_record(record_id: int, cid: str = Depends(client_id)):
    if not db.delete(cid, record_id):
        raise HTTPException(404, "Record not found")
    return {"deleted": record_id}


app.mount("/", StaticFiles(directory=STATIC, html=True), name="static")
