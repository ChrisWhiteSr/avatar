"""Run from a private directory with speech.key and a loopback Tailscale Serve proxy."""
import base64
import secrets
import sys
from pathlib import Path
from threading import Lock

import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool

from speech import Speech

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
busy = Lock()


@app.post("/{operation}")
async def run(operation: str, request: Request):
    if not secrets.compare_digest(request.headers.get("authorization", ""), authorization):
        raise HTTPException(401)
    if request.headers.get("content-length") is None or int(request.headers["content-length"]) > 16_000_000:
        raise HTTPException(413)
    data = await request.json()
    return await run_in_threadpool(infer, operation, data)


def infer(operation, data):
    if not busy.acquire(False):
        raise HTTPException(503)
    try:
        if operation == "hear":
            engine.vocabulary = data["vocabulary"]
            return engine.hear(np.frombuffer(base64.b64decode(data["audio"]), "<f4"))
        if operation == "speak":
            result = engine.speak(data["text"], data["voice"])
            if result:
                result["pcm"] = base64.b64encode(result["pcm"]).decode()
            return result
        raise HTTPException(404)
    finally:
        busy.release()


if __name__ == "__main__":
    token = Path("speech.key").read_text().strip()
    if len(token) < 32:
        sys.exit("Missing or short speech.key")
    authorization = "Bearer " + token
    engine = Speech(sys.argv[1], device="cuda")
    uvicorn.run(app, host="127.0.0.1", port=8792, access_log=False)
