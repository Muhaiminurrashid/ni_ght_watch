"""Night Watch - FastAPI entrypoint.

Run (SINGLE worker - state is in memory):
    uvicorn app:app --host 0.0.0.0 --port ${PORT:-8000}
"""
import json
import logging

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

import core

logging.basicConfig(level=logging.INFO)
app = FastAPI(title="Night Watch", docs_url=None, redoc_url=None)


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.post("/decide")
async def decide(request: Request):
    raw = await request.body()
    try:
        ev = json.loads(raw)
    except Exception:
        return JSONResponse({"error": "MALFORMED_JSON"}, status_code=400)
    if not isinstance(ev, dict):
        return JSONResponse({"error": "MALFORMED_JSON"}, status_code=400)
    status, body = await core.handle(ev)
    return JSONResponse(body, status_code=status)
