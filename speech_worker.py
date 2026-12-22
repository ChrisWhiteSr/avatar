"""Run from a private directory with speech.key and a loopback Tailscale Serve proxy.
Add a voices folder (scripts/design_voices.py) to offer Chatterbox Turbo and Qwen3-TTS as well."""
import asyncio
import base64
import json
import logging
import secrets
import sys
import threading
import time
from pathlib import Path

import numpy as np
import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse

import health
from speech import Speech

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
# Hearing doesn't wait for speaking. A stuck request must not pile up others behind it
busy = {"hear": threading.Lock(), "speak": threading.Lock()}
engines = None


@app.post("/{operation}")
async def run(operation: str, request: Request):
    if not secrets.compare_digest(request.headers.get("authorization", ""), authorization):
        raise HTTPException(401)
    if request.headers.get("content-length") is None or int(request.headers["content-length"]) > 16_000_000:
        raise HTTPException(413)
    data = await request.json()
    if operation in busy:
        return await run_in_threadpool(infer, operation, data)
    if operation == "health":
        return {"running": time.time() - health.started, "engine": engines.name if engines and engines.model else None,
                "computer": await run_in_threadpool(health.computer), "log": list(health.recent)[-10:]}
    if operation not in ("prepare", "say") or not engines:
        raise HTTPException(404)
    try:
        state = engines.prepare(data["engine"])
    except KeyError:
        raise HTTPException(404)
    if operation == "prepare" or state["state"] != "ready":
        return state
    return StreamingResponse(say(data), media_type="application/x-ndjson")


def infer(operation, data):
    if not busy[operation].acquire(timeout=0.2):
        raise HTTPException(503)
    try:
        if operation == "hear":
            engine.vocabulary = data["vocabulary"]
            return engine.hear(np.frombuffer(base64.b64decode(data["audio"]), "<f4"))
        return packed(engine.speak(data["text"], data["voice"]))
    finally:
        busy[operation].release()


def packed(result):
    return result and {**result, "pcm": base64.b64encode(result["pcm"]).decode()}


async def say(data):
    """One line of JSON per piece of the sentence, then an empty object. If the avatar hangs up, the model stops."""
    stop, loop, out = threading.Event(), asyncio.get_running_loop(), asyncio.Queue()
    try:
        engines.say(data["engine"], data["voice"], data["text"], stop, lambda x: loop.call_soon_threadsafe(out.put_nowait, x))
        while (piece := await out.get()) is not None:
            if isinstance(piece, Exception):
                yield json.dumps({"error": str(piece)}) + "\n"
                return
            yield json.dumps(packed(piece)) + "\n"
        yield "{}\n"
    finally:
        stop.set()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger().addHandler(health.Remember())
    for noisy in ("httpx", "faster_whisper"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    token = Path("speech.key").read_text().strip()
    if len(token) < 32:
        sys.exit("Missing or short speech.key")
    authorization = "Bearer " + token
    engine = Speech(sys.argv[1], device="cuda")
    if Path("voices/voices.json").exists():
        from align import Aligner
        from engines import Engines
        engines = Engines(Aligner())
    logging.info("ready, voice models: %s", "all" if engines else "Kokoro only")
    uvicorn.run(app, host="127.0.0.1", port=int(sys.argv[2]) if len(sys.argv) > 2 else 8792, access_log=False)
